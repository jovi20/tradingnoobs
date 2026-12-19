"""Stateless read-only proxy and bounded in-memory cache for Finhub feed v1."""
from __future__ import annotations

from collections import OrderedDict
from dataclasses import dataclass
from datetime import datetime, timezone
import json
from pathlib import Path
import re
import threading
import time
from typing import Any, Optional
from urllib.parse import urlparse

import httpx
from pydantic import ValidationError

from config import FinhubFeedSettings, get_finhub_feed_settings
from research_schemas import (
    ResearchAdjacentBrief,
    ResearchBriefDetailResponse,
    ResearchBriefSummary,
    ResearchCall,
    ResearchFeedCounts,
    ResearchFeedIndexResponse,
)

EXPECTED_SCHEMA_VERSION = "finhub.feed.v1"
BRIEF_ID_PATTERN = re.compile(r"^\d{4}-\d{2}-\d{2}-(?:morning|preopen)(?:-\d+)?$")
MAX_CACHED_BRIEFS = 16


class ResearchBriefNotFoundError(Exception):
    """Raised when a requested research brief ID is invalid or absent."""


class ResearchSourceUnavailableError(Exception):
    """Raised when the research source cannot serve a requested brief."""

    def __init__(self, message: str, *, archive_base_url: str):
        super().__init__(message)
        self.archive_base_url = archive_base_url


@dataclass
class _CachedIndex:
    source_key: str
    schema_version: str
    source_revision: Optional[str]
    generated_at: str
    fetched_at: str
    archive_base_url: str
    counts: ResearchFeedCounts
    briefs: list[ResearchBriefSummary]
    etag: Optional[str]
    expires_at: float


@dataclass
class _CachedDetail:
    source_key: str
    payload: ResearchBriefDetailResponse
    etag: Optional[str]
    expires_at: float


_cache_lock = threading.Lock()
_index_cache: Optional[_CachedIndex] = None
_detail_cache: OrderedDict[str, _CachedDetail] = OrderedDict()


def clear_finhub_feed_cache() -> None:
    """Reset in-memory cache (used by tests)."""
    global _index_cache
    with _cache_lock:
        _index_cache = None
        _detail_cache.clear()


def _utc_now_iso() -> str:
    return datetime.now(timezone.utc).isoformat().replace("+00:00", "Z")


def _clean_archive_base_url(value: Optional[str]) -> str:
    raw = (value or "https://finhub.101465.xyz").strip().rstrip("/")
    parsed = urlparse(raw)
    if parsed.scheme in ("https", "http") and parsed.netloc:
        return raw
    return "https://finhub.101465.xyz"


def _validate_feed_base_url(value: str) -> str:
    cleaned = value.strip().rstrip("/")
    parsed = urlparse(cleaned)
    if parsed.scheme == "https" and parsed.netloc:
        return cleaned
    if parsed.scheme == "http" and parsed.hostname in ("127.0.0.1", "localhost"):
        return cleaned
    raise ValueError("Unsupported Finhub feed base URL")


def _resolve_source(settings: FinhubFeedSettings) -> tuple[Optional[str], Optional[str]]:
    local_dir = (settings.finhub_feed_local_dir or "").strip()
    if local_dir:
        return ("local", str(Path(local_dir).expanduser()))
    base_url = (settings.finhub_feed_base_url or "").strip()
    if base_url:
        return ("http", _validate_feed_base_url(base_url))
    return (None, None)


def _join_archive_url(archive_base_url: str, archive_path: str) -> str:
    clean_path = archive_path if archive_path.startswith("/") else f"/{archive_path}"
    return f"{archive_base_url}{clean_path}"


def _parse_summary(raw: Any, archive_base_url: str) -> ResearchBriefSummary:
    if not isinstance(raw, dict):
        raise ValueError("Invalid brief summary entry")
    brief_id = raw.get("id")
    if not isinstance(brief_id, str) or not BRIEF_ID_PATTERN.fullmatch(brief_id):
        raise ValueError(f"Invalid brief id: {brief_id!r}")
    archive_path = raw.get("archive_path")
    if not isinstance(archive_path, str) or not archive_path.startswith("/brief/"):
        raise ValueError(f"Invalid archive_path for {brief_id}")
    call_raw = raw.get("call")
    call = ResearchCall.model_validate(call_raw) if call_raw is not None else None
    return ResearchBriefSummary(
        id=brief_id,
        date=str(raw["date"]),
        coverage_date=raw.get("coverage_date"),
        session=raw["session"],
        type=raw["type"],
        revision=int(raw.get("revision", 1)),
        label=str(raw["label"]),
        title=str(raw["title"]),
        summary=str(raw.get("summary", "")),
        structured=bool(raw.get("structured", False)),
        published_at=raw.get("published_at"),
        archive_path=archive_path,
        archive_url=_join_archive_url(archive_base_url, archive_path),
        source_path=str(raw.get("source_path", f"brief/{brief_id}.md")),
        content_sha256=str(raw["content_sha256"]),
        call=call,
    )


def _validate_index_payload(raw: Any, fallback_archive_base_url: str) -> tuple[str, Optional[str], str, str, ResearchFeedCounts, list[ResearchBriefSummary]]:
    if not isinstance(raw, dict):
        raise ValueError("Index payload must be a JSON object")
    schema_version = raw.get("schema_version")
    if schema_version != EXPECTED_SCHEMA_VERSION:
        raise ValueError(f"Unsupported feed schema version: {schema_version!r}")
    generated_at = raw.get("generated_at")
    if not isinstance(generated_at, str) or not generated_at.strip():
        raise ValueError("Missing generated_at")
    archive_base_url = _clean_archive_base_url(raw.get("archive_base_url") or fallback_archive_base_url)
    raw_briefs = raw.get("briefs")
    if not isinstance(raw_briefs, list):
        raise ValueError("Missing briefs array")
    seen: set[str] = set()
    briefs: list[ResearchBriefSummary] = []
    for item in raw_briefs:
        summary = _parse_summary(item, archive_base_url)
        if summary.id in seen:
            raise ValueError(f"Duplicate brief id: {summary.id}")
        seen.add(summary.id)
        briefs.append(summary)
    counts = ResearchFeedCounts.model_validate(raw.get("counts"))
    if counts.total != len(briefs):
        raise ValueError("Index counts.total does not match briefs length")
    source_revision = raw.get("source_revision")
    if source_revision is not None and not isinstance(source_revision, str):
        raise ValueError("Invalid source_revision")
    return schema_version, source_revision, generated_at, archive_base_url, counts, briefs


def _validate_detail_payload(
    raw: Any,
    expected_brief_id: str,
    fallback_archive_base_url: str,
    fetched_at: str,
    *,
    stale: bool = False,
) -> ResearchBriefDetailResponse:
    if not isinstance(raw, dict):
        raise ValueError("Detail payload must be a JSON object")
    schema_version = raw.get("schema_version")
    if schema_version != EXPECTED_SCHEMA_VERSION:
        raise ValueError(f"Unsupported feed schema version: {schema_version!r}")
    generated_at = raw.get("generated_at")
    if not isinstance(generated_at, str) or not generated_at.strip():
        raise ValueError("Missing generated_at")
    archive_base_url = _clean_archive_base_url(raw.get("archive_base_url") or fallback_archive_base_url)
    summary = _parse_summary(raw, archive_base_url)
    if summary.id != expected_brief_id:
        raise ValueError("Detail brief id mismatch")
    content_markdown = raw.get("content_markdown")
    if not isinstance(content_markdown, str):
        raise ValueError("Missing content_markdown")
    prev_raw = raw.get("prev")
    next_raw = raw.get("next")
    return ResearchBriefDetailResponse(
        **summary.model_dump(),
        schema_version=schema_version,
        source_revision=raw.get("source_revision"),
        generated_at=generated_at,
        fetched_at=fetched_at,
        archive_base_url=archive_base_url,
        stale=stale,
        content_markdown=content_markdown,
        prev=ResearchAdjacentBrief.model_validate(prev_raw) if prev_raw is not None else None,
        next=ResearchAdjacentBrief.model_validate(next_raw) if next_raw is not None else None,
    )


def _access_headers(settings: FinhubFeedSettings, etag: Optional[str]) -> dict[str, str]:
    headers = {"Accept": "application/json"}
    client_id = (settings.finhub_access_client_id or "").strip()
    client_secret = (settings.finhub_access_client_secret or "").strip()
    if client_id and client_secret:
        headers["CF-Access-Client-Id"] = client_id
        headers["CF-Access-Client-Secret"] = client_secret
    if etag:
        headers["If-None-Match"] = etag
    return headers


def _fetch_http_json(
    url: str,
    settings: FinhubFeedSettings,
    *,
    etag: Optional[str] = None,
) -> tuple[int, Optional[Any], Optional[str]]:
    headers = _access_headers(settings, etag)
    with httpx.Client(timeout=settings.finhub_feed_timeout_seconds, follow_redirects=False) as client:
        response = client.get(url, headers=headers)
    if response.status_code == 304:
        return 304, None, response.headers.get("etag") or etag
    if response.status_code == 404:
        return 404, None, None
    if response.status_code in (301, 302, 303, 307, 308, 401, 403):
        raise RuntimeError("研究源访问未通过授权校验")
    if response.status_code != 200:
        raise RuntimeError(f"研究源暂时不可用（HTTP {response.status_code}）")
    content_type = response.headers.get("content-type", "").lower()
    if "html" in content_type:
        raise RuntimeError("研究源返回了登录页而非结构化索引")
    try:
        return 200, response.json(), response.headers.get("etag")
    except ValueError as exc:
        raise RuntimeError("研究源返回内容不是有效 JSON") from exc


def _read_local_json(base_dir: str, relative_path: str) -> tuple[int, Optional[Any], Optional[str]]:
    root = Path(base_dir).resolve()
    target = (root / relative_path).resolve()
    if root != target and root not in target.parents:
        return 404, None, None
    if not target.is_file():
        return 404, None, None
    stat = target.stat()
    etag = f"local-{stat.st_mtime_ns}-{stat.st_size}"
    raw = json.loads(target.read_text(encoding="utf-8"))
    return 200, raw, etag


def _build_index_response(
    cached: _CachedIndex,
    *,
    stale: bool = False,
    error_message: Optional[str] = None,
    session: Optional[str] = None,
    verdict: Optional[str] = None,
    limit: Optional[int] = None,
) -> ResearchFeedIndexResponse:
    filtered = cached.briefs
    if session:
        filtered = [item for item in filtered if item.session == session]
    if verdict:
        if verdict == "read_only":
            filtered = [item for item in filtered if item.call is None]
        else:
            filtered = [item for item in filtered if item.call is not None and item.call.verdict == verdict]
    if limit is not None:
        filtered = filtered[:limit]
    return ResearchFeedIndexResponse(
        status="STALE" if stale else "READY",
        schema_version=cached.schema_version,
        source_revision=cached.source_revision,
        generated_at=cached.generated_at,
        fetched_at=cached.fetched_at,
        archive_base_url=cached.archive_base_url,
        stale=stale,
        error_message=error_message,
        counts=cached.counts,
        latest=cached.briefs[0] if cached.briefs else None,
        briefs=filtered,
    )


def get_research_index(
    *,
    refresh: bool = False,
    session: Optional[str] = None,
    verdict: Optional[str] = None,
    limit: Optional[int] = None,
    settings: Optional[FinhubFeedSettings] = None,
) -> ResearchFeedIndexResponse:
    """Return validated Finhub feed index, preserving last valid cache on transient failures."""
    global _index_cache
    cfg = settings or get_finhub_feed_settings()
    fallback_archive = _clean_archive_base_url(cfg.finhub_archive_base_url)
    try:
        mode, location = _resolve_source(cfg)
    except ValueError:
        return ResearchFeedIndexResponse(
            status="UNAVAILABLE",
            archive_base_url=fallback_archive,
            error_message="研究源地址配置无效",
        )
    if mode is None or location is None:
        return ResearchFeedIndexResponse(
            status="UNCONFIGURED",
            archive_base_url=fallback_archive,
            error_message="尚未配置 Finhub 研究源，可先直接打开原站查看归档。",
        )

    source_key = f"{mode}:{location}"
    now_mono = time.monotonic()
    with _cache_lock:
        cached = _index_cache if _index_cache and _index_cache.source_key == source_key else None
        if cached and not refresh and now_mono < cached.expires_at:
            return _build_index_response(cached, session=session, verdict=verdict, limit=limit)
        previous_etag = cached.etag if cached else None

    try:
        if mode == "local":
            status_code, raw, new_etag = _read_local_json(location, "index.json")
            if status_code == 404:
                raise RuntimeError("未找到本地研究索引文件")
        else:
            status_code, raw, new_etag = _fetch_http_json(
                f"{location}/index.json",
                cfg,
                etag=previous_etag if not refresh else None,
            )
            if status_code == 404:
                raise RuntimeError("研究源索引文件不存在")

        ttl = max(int(cfg.finhub_feed_cache_ttl_seconds), 5)
        fetched_at = _utc_now_iso()

        if status_code == 304 and cached is not None:
            refreshed = _CachedIndex(
                source_key=cached.source_key,
                schema_version=cached.schema_version,
                source_revision=cached.source_revision,
                generated_at=cached.generated_at,
                fetched_at=fetched_at,
                archive_base_url=cached.archive_base_url,
                counts=cached.counts,
                briefs=cached.briefs,
                etag=new_etag or cached.etag,
                expires_at=time.monotonic() + ttl,
            )
            with _cache_lock:
                _index_cache = refreshed
            return _build_index_response(refreshed, session=session, verdict=verdict, limit=limit)

        schema_version, source_revision, generated_at, archive_base_url, counts, briefs = (
            _validate_index_payload(raw, fallback_archive)
        )
        updated = _CachedIndex(
            source_key=source_key,
            schema_version=schema_version,
            source_revision=source_revision,
            generated_at=generated_at,
            fetched_at=fetched_at,
            archive_base_url=archive_base_url,
            counts=counts,
            briefs=briefs,
            etag=new_etag,
            expires_at=time.monotonic() + ttl,
        )
        with _cache_lock:
            _index_cache = updated
        return _build_index_response(updated, session=session, verdict=verdict, limit=limit)
    except (RuntimeError, ValueError, ValidationError, httpx.HTTPError, OSError) as exc:
        safe_message = (
            str(exc)
            if isinstance(exc, RuntimeError)
            else "研究源暂时不可用，已保留原站入口。"
        )
        if cached is not None:
            return _build_index_response(
                cached,
                stale=True,
                error_message=safe_message,
                session=session,
                verdict=verdict,
                limit=limit,
            )
        return ResearchFeedIndexResponse(
            status="UNAVAILABLE",
            archive_base_url=fallback_archive,
            error_message=safe_message,
        )


def get_research_brief_detail(
    brief_id: str,
    *,
    refresh: bool = False,
    settings: Optional[FinhubFeedSettings] = None,
) -> ResearchBriefDetailResponse:
    """Load one validated Finhub brief detail on demand with bounded memory cache."""
    if not BRIEF_ID_PATTERN.fullmatch(brief_id):
        raise ResearchBriefNotFoundError("研究报告不存在")

    cfg = settings or get_finhub_feed_settings()
    fallback_archive = _clean_archive_base_url(cfg.finhub_archive_base_url)
    try:
        mode, location = _resolve_source(cfg)
    except ValueError as exc:
        raise ResearchSourceUnavailableError(
            "研究源地址配置无效",
            archive_base_url=fallback_archive,
        ) from exc
    if mode is None or location is None:
        raise ResearchSourceUnavailableError(
            "尚未配置 Finhub 研究源，请直接访问原站查看。",
            archive_base_url=fallback_archive,
        )

    source_key = f"{mode}:{location}"
    cache_key = f"{source_key}:{brief_id}"
    now_mono = time.monotonic()
    with _cache_lock:
        cached = _detail_cache.get(cache_key)
        if cached and not refresh and now_mono < cached.expires_at:
            _detail_cache.move_to_end(cache_key)
            return cached.payload
        previous_etag = cached.etag if cached else None

    try:
        if mode == "local":
            status_code, raw, new_etag = _read_local_json(location, f"briefs/{brief_id}.json")
        else:
            status_code, raw, new_etag = _fetch_http_json(
                f"{location}/briefs/{brief_id}.json",
                cfg,
                etag=previous_etag if not refresh else None,
            )
        if status_code == 404:
            raise ResearchBriefNotFoundError("研究报告不存在")

        ttl = max(int(cfg.finhub_feed_cache_ttl_seconds), 5)
        fetched_at = _utc_now_iso()

        if status_code == 304 and cached is not None:
            refreshed_payload = cached.payload.model_copy(update={"fetched_at": fetched_at, "stale": False})
            refreshed = _CachedDetail(
                source_key=source_key,
                payload=refreshed_payload,
                etag=new_etag or cached.etag,
                expires_at=time.monotonic() + ttl,
            )
            with _cache_lock:
                _detail_cache[cache_key] = refreshed
                _detail_cache.move_to_end(cache_key)
            return refreshed_payload

        detail = _validate_detail_payload(raw, brief_id, fallback_archive, fetched_at, stale=False)
        entry = _CachedDetail(
            source_key=source_key,
            payload=detail,
            etag=new_etag,
            expires_at=time.monotonic() + ttl,
        )
        with _cache_lock:
            _detail_cache[cache_key] = entry
            _detail_cache.move_to_end(cache_key)
            while len(_detail_cache) > MAX_CACHED_BRIEFS:
                _detail_cache.popitem(last=False)
        return detail
    except ResearchBriefNotFoundError:
        raise
    except (RuntimeError, ValueError, ValidationError, httpx.HTTPError, OSError) as exc:
        if cached is not None:
            return cached.payload.model_copy(update={"stale": True})
        safe_message = (
            str(exc)
            if isinstance(exc, RuntimeError)
            else "研究报告暂时无法加载，可直接打开 Finhub 原站阅读。"
        )
        raise ResearchSourceUnavailableError(
            safe_message,
            archive_base_url=fallback_archive,
        ) from exc
