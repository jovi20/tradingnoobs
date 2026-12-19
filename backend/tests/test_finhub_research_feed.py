from __future__ import annotations

import json
from pathlib import Path
import tempfile
import unittest
from unittest.mock import patch

from fastapi.testclient import TestClient
from sqlalchemy import create_engine
from sqlalchemy.orm import sessionmaker
from sqlalchemy.pool import StaticPool

from config import FinhubFeedSettings
from database import Base, get_db
from main import create_app
from models import User
from release_profile import ReleaseProfile
from services.auth_service import create_authenticated_session, create_user
from services.finhub_feed_service import clear_finhub_feed_cache


def _sample_feed_fixture(root: Path) -> None:
    briefs_dir = root / "briefs"
    briefs_dir.mkdir(parents=True, exist_ok=True)
    index_payload = {
        "schema_version": "finhub.feed.v1",
        "source_system": "FINHUB",
        "source_revision": "fcad11f",
        "generated_at": "2026-12-14T11:57:00Z",
        "archive_base_url": "https://finhub.101465.xyz",
        "counts": {
            "total": 4,
            "with_call": 3,
            "structured": 3,
            "pending_review": 1,
            "read_only": 1,
            "verdicts": {
                "pending": 1,
                "hit": 1,
                "partial": 0,
                "mixed": 0,
                "missed": 1,
                "falsified": 0,
                "logged": 0,
            },
        },
        "briefs": [
            {
                "id": "2026-12-14-morning",
                "date": "2026-12-14",
                "coverage_date": "2026-12-11",
                "session": "morning",
                "type": "morning",
                "revision": 1,
                "label": "晨报",
                "title": "美股晨报｜跨日覆盖样本",
                "summary": "跨日覆盖摘要",
                "structured": True,
                "published_at": "2026-12-14T07:05:00+08:00",
                "archive_path": "/brief/2026-12-14-morning",
                "detail_path": "/feed/v1/briefs/2026-12-14-morning.json",
                "source_path": "brief/2026-12-14-morning.md",
                "content_sha256": "a" * 64,
                "call": {
                    "claim": "甲守住支撑，乙暂不加仓。",
                    "confidence": "medium",
                    "confidence_label": "中",
                    "basis": "成交量与溢价约束",
                    "falsifier": "收盘跌破支撑记未兑现",
                    "verdict": "pending",
                    "verdict_label": "待核对",
                    "reviewed_at": None,
                    "review": "",
                },
            },
            {
                "id": "2026-12-10-preopen-2",
                "date": "2026-12-10",
                "coverage_date": "2026-12-10",
                "session": "preopen",
                "type": "preopen",
                "revision": 2,
                "label": "盘前",
                "title": "盘前修订版",
                "summary": "同日第二份报告",
                "structured": True,
                "published_at": None,
                "archive_path": "/brief/2026-12-10-preopen-2",
                "detail_path": "/feed/v1/briefs/2026-12-10-preopen-2.json",
                "source_path": "brief/2026-12-10-preopen-2.md",
                "content_sha256": "b" * 64,
                "call": {
                    "claim": "不追高。",
                    "confidence": "high",
                    "confidence_label": "高",
                    "basis": "溢价超限",
                    "falsifier": "溢价回落且放量",
                    "verdict": "hit",
                    "verdict_label": "兑现",
                    "reviewed_at": "2026-12-11",
                    "review": "条件未触发。",
                },
            },
            {
                "id": "2026-12-10-preopen",
                "date": "2026-12-10",
                "coverage_date": "2026-12-10",
                "session": "preopen",
                "type": "preopen",
                "revision": 1,
                "label": "盘前",
                "title": "盘前首版",
                "summary": "同日首份报告",
                "structured": True,
                "published_at": None,
                "archive_path": "/brief/2026-12-10-preopen",
                "detail_path": "/feed/v1/briefs/2026-12-10-preopen.json",
                "source_path": "brief/2026-12-10-preopen.md",
                "content_sha256": "c" * 64,
                "call": {
                    "claim": "防守观望。",
                    "confidence": "medium",
                    "confidence_label": "中",
                    "basis": "亚洲走弱",
                    "falsifier": "双线站上记未兑现",
                    "verdict": "missed",
                    "verdict_label": "未兑现",
                    "reviewed_at": "2026-12-11",
                    "review": "收盘反弹站上检验线。",
                },
            },
            {
                "id": "2026-08-03-morning",
                "date": "2026-08-03",
                "coverage_date": "2026-08-02",
                "session": "morning",
                "type": "morning",
                "revision": 1,
                "label": "晨报",
                "title": "无判断旧文",
                "summary": "历史旧文仅阅读",
                "structured": False,
                "published_at": None,
                "archive_path": "/brief/2026-08-03-morning",
                "detail_path": "/feed/v1/briefs/2026-08-03-morning.json",
                "source_path": "brief/2026-08-03-morning.md",
                "content_sha256": "d" * 64,
                "call": None,
            },
        ],
    }
    (root / "index.json").write_text(json.dumps(index_payload, ensure_ascii=False), encoding="utf-8")

    briefs = index_payload["briefs"]
    for idx, item in enumerate(briefs):
        prev_item = briefs[idx - 1] if idx > 0 else None
        next_item = briefs[idx + 1] if idx + 1 < len(briefs) else None
        detail_payload = {
            "schema_version": "finhub.feed.v1",
            "source_system": "FINHUB",
            "source_revision": "fcad11f",
            "generated_at": "2026-12-14T11:57:00Z",
            "archive_base_url": "https://finhub.101465.xyz",
            **item,
            "content_markdown": f"# {item['title']}\n\n|代码|收盘价|\n|---|---:|\n|MU|$756.75|\n\n正文内容。",
            "prev": (
                {
                    "id": prev_item["id"],
                    "date": prev_item["date"],
                    "label": prev_item["label"],
                    "title": prev_item["title"],
                    "claim": prev_item["call"]["claim"] if prev_item["call"] else None,
                }
                if prev_item
                else None
            ),
            "next": (
                {
                    "id": next_item["id"],
                    "date": next_item["date"],
                    "label": next_item["label"],
                    "title": next_item["title"],
                    "claim": next_item["call"]["claim"] if next_item["call"] else None,
                }
                if next_item
                else None
            ),
        }
        (briefs_dir / f"{item['id']}.json").write_text(
            json.dumps(detail_payload, ensure_ascii=False),
            encoding="utf-8",
        )


class FinhubResearchFeedTests(unittest.TestCase):
    def setUp(self):
        clear_finhub_feed_cache()
        self.engine = create_engine(
            "sqlite:///:memory:",
            connect_args={"check_same_thread": False},
            poolclass=StaticPool,
        )
        Base.metadata.create_all(bind=self.engine)
        self.SessionLocal = sessionmaker(autocommit=False, autoflush=False, bind=self.engine)

        self.app = create_app(ReleaseProfile.JOURNAL_BASELINE)

        def override_get_db():
            db = self.SessionLocal()
            try:
                yield db
            finally:
                db.close()

        self.app.dependency_overrides[get_db] = override_get_db
        self.client = TestClient(self.app)

        with self.SessionLocal() as db:
            user = create_user(
                db,
                "reader@example.com",
                "StrongPassword123!",
                timezone_name="Asia/Shanghai",
            )
            self.token = create_authenticated_session(db, user, "pytest")

        self.headers = {"Authorization": f"Bearer {self.token}"}

    def tearDown(self):
        clear_finhub_feed_cache()
        self.client.close()
        self.engine.dispose()

    def test_requires_authentication(self):
        self.assertEqual(self.client.get("/api/research/index").status_code, 401)
        self.assertEqual(
            self.client.get("/api/research/briefs/2026-12-14-morning").status_code,
            401,
        )

    def test_unconfigured_source_degrades_gracefully(self):
        settings = FinhubFeedSettings(
            finhub_feed_base_url=None,
            finhub_feed_local_dir=None,
            finhub_archive_base_url="https://finhub.101465.xyz",
        )
        with patch("services.finhub_feed_service.get_finhub_feed_settings", return_value=settings):
            res = self.client.get("/api/research/index", headers=self.headers)
        self.assertEqual(res.status_code, 200)
        body = res.json()
        self.assertEqual(body["status"], "UNCONFIGURED")
        self.assertEqual(body["briefs"], [])
        self.assertEqual(body["archive_base_url"], "https://finhub.101465.xyz")

    def test_local_feed_reads_revisions_legacy_and_filters(self):
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            _sample_feed_fixture(root)
            settings = FinhubFeedSettings(finhub_feed_local_dir=str(root))
            with patch("services.finhub_feed_service.get_finhub_feed_settings", return_value=settings):
                index_res = self.client.get("/api/research/index", headers=self.headers)
                self.assertEqual(index_res.status_code, 200)
                data = index_res.json()
                self.assertEqual(data["status"], "READY")
                self.assertEqual(data["counts"]["total"], 4)
                self.assertEqual(data["latest"]["id"], "2026-12-14-morning")
                self.assertEqual(data["latest"]["coverage_date"], "2026-12-11")
                self.assertEqual(data["latest"]["published_at"], "2026-12-14T07:05:00+08:00")
                self.assertEqual(
                    data["latest"]["archive_url"],
                    "https://finhub.101465.xyz/brief/2026-12-14-morning",
                )

                preopen_res = self.client.get("/api/research/index?session=preopen", headers=self.headers)
                self.assertEqual([item["id"] for item in preopen_res.json()["briefs"]], [
                    "2026-12-10-preopen-2",
                    "2026-12-10-preopen",
                ])

                legacy_res = self.client.get("/api/research/index?verdict=read_only", headers=self.headers)
                self.assertEqual([item["id"] for item in legacy_res.json()["briefs"]], ["2026-08-03-morning"])
                self.assertIsNone(legacy_res.json()["briefs"][0]["call"])

                detail_res = self.client.get(
                    "/api/research/briefs/2026-12-10-preopen-2",
                    headers=self.headers,
                )
                self.assertEqual(detail_res.status_code, 200)
                detail = detail_res.json()
                self.assertEqual(detail["revision"], 2)
                self.assertEqual(detail["prev"]["id"], "2026-12-14-morning")
                self.assertEqual(detail["next"]["id"], "2026-12-10-preopen")
                self.assertIn("|MU|$756.75|", detail["content_markdown"])

    def test_invalid_brief_id_and_traversal_return_404(self):
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            _sample_feed_fixture(root)
            settings = FinhubFeedSettings(finhub_feed_local_dir=str(root))
            with patch("services.finhub_feed_service.get_finhub_feed_settings", return_value=settings):
                for bad_id in ("..%2Findex", "2026-12-14-evil", "not-valid", "2026-12-31-morning"):
                    res = self.client.get(f"/api/research/briefs/{bad_id}", headers=self.headers)
                    self.assertEqual(res.status_code, 404, bad_id)

    def test_stale_fallback_preserves_last_valid_index_on_corrupted_refresh(self):
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            _sample_feed_fixture(root)
            settings = FinhubFeedSettings(
                finhub_feed_local_dir=str(root),
                finhub_feed_cache_ttl_seconds=60,
            )
            with patch("services.finhub_feed_service.get_finhub_feed_settings", return_value=settings):
                first = self.client.get("/api/research/index", headers=self.headers)
                self.assertEqual(first.status_code, 200)
                self.assertEqual(first.json()["status"], "READY")

                # Corrupt index.json; forced refresh must keep last validated index and flag STALE.
                (root / "index.json").write_text('{"schema_version":"broken"}', encoding="utf-8")
                second = self.client.get("/api/research/index?refresh=true", headers=self.headers)
                self.assertEqual(second.status_code, 200)
                body = second.json()
                self.assertEqual(body["status"], "STALE")
                self.assertTrue(body["stale"])
                self.assertEqual(len(body["briefs"]), 4)
                self.assertEqual(body["latest"]["id"], "2026-12-14-morning")

    def test_http_mode_sends_access_service_token_handles_304_and_hides_secrets(self):
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            _sample_feed_fixture(root)
            index_data = json.loads((root / "index.json").read_text(encoding="utf-8"))

        calls: list[dict[str, str]] = []

        class FakeResponse:
            def __init__(self, status_code: int, payload=None, headers=None):
                self.status_code = status_code
                self._payload = payload
                self.headers = headers or {"content-type": "application/json"}

            def json(self):
                return self._payload

        responses = [
            FakeResponse(200, index_data, {"content-type": "application/json", "etag": '"v1-etag"'}),
            FakeResponse(304, None, {"etag": '"v1-etag"'}),
            FakeResponse(403, None, {"content-type": "text/html"}),
        ]

        class FakeClient:
            def __init__(self, *args, **kwargs):
                pass

            def __enter__(self):
                return self

            def __exit__(self, *args):
                return False

            def get(self, url, headers=None):
                calls.append({"url": url, **(headers or {})})
                return responses.pop(0)

        secret_id = "cf-id-secret-value"
        secret_key = "cf-key-secret-value"
        settings = FinhubFeedSettings(
            finhub_feed_base_url="https://finhub.101465.xyz/feed/v1",
            finhub_access_client_id=secret_id,
            finhub_access_client_secret=secret_key,
            finhub_feed_cache_ttl_seconds=5,
        )
        with (
            patch("services.finhub_feed_service.get_finhub_feed_settings", return_value=settings),
            patch("services.finhub_feed_service.httpx.Client", FakeClient),
        ):
            r1 = self.client.get("/api/research/index", headers=self.headers)
            self.assertEqual(r1.status_code, 200)
            self.assertEqual(r1.json()["status"], "READY")
            self.assertEqual(calls[0]["CF-Access-Client-Id"], secret_id)
            self.assertEqual(calls[0]["CF-Access-Client-Secret"], secret_key)

            # Force cache expiry via monotonic shift -> sends If-None-Match and preserves cache on 304.
            with patch("services.finhub_feed_service.time.monotonic", return_value=10**9):
                r2 = self.client.get("/api/research/index", headers=self.headers)
                self.assertEqual(r2.status_code, 200)
                self.assertEqual(r2.json()["status"], "READY")
                self.assertEqual(calls[1]["If-None-Match"], '"v1-etag"')

            # Access rejection on forced refresh must return STALE without leaking secrets.
            r3 = self.client.get("/api/research/index?refresh=true", headers=self.headers)
            self.assertEqual(r3.status_code, 200)
            self.assertEqual(r3.json()["status"], "STALE")
            self.assertNotIn(secret_id, r3.text)
            self.assertNotIn(secret_key, r3.text)


if __name__ == "__main__":
    unittest.main()
