"""Owner-scoped research linking, post-market execution checks, and desensitized AI review builder."""
from __future__ import annotations

from datetime import datetime, timezone
from decimal import Decimal
from typing import Optional

from fastapi import HTTPException
from sqlalchemy.orm import Session

from models import (
    AssetMaster,
    PositionEvent,
    PositionResearchLink,
    ResearchExecutionCheck,
    TradeInstrument,
    TradingPosition,
)
from research_schemas import (
    CrossReviewEvidenceRef,
    CrossReviewPreviewResponse,
    PositionResearchLinkCreate,
    PositionResearchLinkResponse,
    PositionResearchLinkUpdate,
    ResearchExecutionCheckCreate,
    ResearchExecutionCheckResponse,
    ResearchExecutionCheckUpdate,
)
from services.finhub_feed_service import (
    BRIEF_ID_PATTERN,
    get_research_index,
)

EXECUTION_STATUS_LABELS = {
    "FOLLOWED": "按计划执行",
    "NO_ACTION_PLANNED": "按纪律观望（零成交）",
    "DEVIATED": "执行偏离",
    "ADJUSTED_WITH_REASON": "有理由调整",
    "MISSED_EXECUTION": "未执行",
    "INSUFFICIENT_EVIDENCE": "证据不足",
}

TIMING_STATUS_LABELS = {
    "AVAILABLE_BEFORE_TRADE": "事前可用",
    "RETROACTIVE": "事后补记",
    "UNKNOWN_TIMING": "时序未知（仅日期）",
}

EXCLUDED_SENSITIVE_FIELDS = [
    "交易账户名称与券商标识",
    "账户净资产与现金余额",
    "用户邮箱与登录凭据",
    "API Key / 外部密钥与完整报表",
]


def _utc(dt: datetime) -> datetime:
    if dt.tzinfo is None:
        return dt.replace(tzinfo=timezone.utc)
    return dt.astimezone(timezone.utc)


def _iso(dt: Optional[datetime]) -> Optional[str]:
    if dt is None:
        return None
    return _utc(dt).isoformat().replace("+00:00", "Z")


def _parse_iso_dt(value: Optional[str]) -> Optional[datetime]:
    if not value:
        return None
    cleaned = value.strip()
    if cleaned.endswith("Z"):
        cleaned = cleaned[:-1] + "+00:00"
    try:
        parsed = datetime.fromisoformat(cleaned)
    except ValueError as exc:
        raise HTTPException(
            status_code=422,
            detail={"code": "INVALID_PUBLISHED_AT", "message": "发布时间格式无效"},
        ) from exc
    if parsed.tzinfo is None:
        raise HTTPException(
            status_code=422,
            detail={"code": "INVALID_PUBLISHED_AT", "message": "发布时间必须包含时区偏移"},
        )
    return parsed.astimezone(timezone.utc)


def _validate_brief_id(brief_id: str) -> str:
    cleaned = brief_id.strip()
    if not BRIEF_ID_PATTERN.fullmatch(cleaned):
        raise HTTPException(
            status_code=422,
            detail={"code": "INVALID_BRIEF_ID", "message": "研究报告 ID 格式无效"},
        )
    return cleaned


def _resolve_brief_metadata(
    brief_id: str,
    *,
    fallback_date: Optional[str] = None,
    fallback_coverage: Optional[str] = None,
    fallback_revision: Optional[str] = None,
    fallback_title: Optional[str] = None,
    fallback_archive_url: Optional[str] = None,
    fallback_published_at: Optional[str] = None,
) -> dict:
    index = get_research_index()
    matched = next((item for item in index.briefs if item.id == brief_id), None)
    if matched is not None:
        return {
            "brief_id": matched.id,
            "brief_date": matched.date,
            "coverage_date": matched.coverage_date,
            "source_revision": index.source_revision,
            "brief_title": matched.title,
            "archive_url": matched.archive_url,
            "published_at": _parse_iso_dt(matched.published_at),
            "call": matched.call,
        }
    archive_base = index.archive_base_url.rstrip("/")
    return {
        "brief_id": brief_id,
        "brief_date": fallback_date or brief_id[:10],
        "coverage_date": fallback_coverage,
        "source_revision": fallback_revision,
        "brief_title": fallback_title or brief_id,
        "archive_url": fallback_archive_url or f"{archive_base}/brief/{brief_id}",
        "published_at": _parse_iso_dt(fallback_published_at),
        "call": None,
    }


def get_owned_truth_position(
    db: Session,
    user_id: int,
    position_public_id: str,
) -> TradingPosition:
    row = (
        db.query(TradingPosition)
        .filter(
            TradingPosition.user_id == user_id,
            TradingPosition.public_id == position_public_id,
        )
        .one_or_none()
    )
    if row is None:
        raise HTTPException(
            status_code=404,
            detail={"code": "POSITION_NOT_FOUND", "message": "交易记录不存在"},
        )
    return row


def get_owned_position_event(
    db: Session,
    user_id: int,
    position_id: int,
    event_public_id: str,
) -> PositionEvent:
    row = (
        db.query(PositionEvent)
        .filter(
            PositionEvent.user_id == user_id,
            PositionEvent.position_id == position_id,
            PositionEvent.public_id == event_public_id,
        )
        .one_or_none()
    )
    if row is None:
        raise HTTPException(
            status_code=404,
            detail={"code": "POSITION_EVENT_NOT_FOUND", "message": "成交事件不存在"},
        )
    return row


def verify_owned_position_public_ids(
    db: Session,
    user_id: int,
    public_ids: list[str],
) -> list[str]:
    cleaned: list[str] = []
    seen: set[str] = set()
    for raw in public_ids:
        pid = raw.strip()
        if not pid or pid in seen:
            continue
        seen.add(pid)
        cleaned.append(pid)
    if not cleaned:
        return []
    found = (
        db.query(TradingPosition.public_id)
        .filter(
            TradingPosition.user_id == user_id,
            TradingPosition.public_id.in_(cleaned),
        )
        .all()
    )
    found_set = {row[0] for row in found}
    if len(found_set) != len(cleaned):
        raise HTTPException(
            status_code=404,
            detail={"code": "POSITION_NOT_FOUND", "message": "关联的交易记录不存在"},
        )
    return cleaned


def classify_link_timing(
    *,
    published_at: Optional[datetime],
    target_trade_time: datetime,
    linked_at: datetime,
) -> tuple[str, bool]:
    trade_utc = _utc(target_trade_time)
    linked_utc = _utc(linked_at)
    plan_retroactive = linked_utc > trade_utc
    if plan_retroactive:
        return "RETROACTIVE", True
    if published_at is None:
        return "UNKNOWN_TIMING", False
    if _utc(published_at) <= trade_utc:
        return "AVAILABLE_BEFORE_TRADE", False
    return "RETROACTIVE", True


def serialize_research_link(
    row: PositionResearchLink,
    *,
    position_public_id: str,
    event_public_id: Optional[str],
) -> PositionResearchLinkResponse:
    return PositionResearchLinkResponse(
        public_id=row.public_id,
        trading_position_public_id=position_public_id,
        position_event_public_id=event_public_id,
        source_system="FINHUB",
        brief_id=row.brief_id,
        brief_date=row.brief_date,
        coverage_date=row.coverage_date,
        source_revision=row.source_revision,
        brief_title=row.brief_title,
        archive_url=row.archive_url,
        published_at=_iso(row.published_at),
        excerpt=row.excerpt,
        locator=row.locator,
        personal_plan=row.personal_plan,
        timing_status=row.timing_status,
        is_plan_retroactive=bool(row.is_plan_retroactive),
        target_trade_time=_iso(row.target_trade_time) or "",
        linked_at=_iso(row.linked_at) or "",
        created_at=_iso(row.created_at) or "",
        updated_at=_iso(row.updated_at) or "",
    )


def list_position_research_links(
    db: Session,
    *,
    user_id: int,
    position_public_id: str,
) -> list[PositionResearchLinkResponse]:
    position = get_owned_truth_position(db, user_id, position_public_id)
    rows = (
        db.query(PositionResearchLink)
        .filter(
            PositionResearchLink.user_id == user_id,
            PositionResearchLink.trading_position_id == position.id,
        )
        .order_by(PositionResearchLink.created_at.desc(), PositionResearchLink.id.desc())
        .all()
    )
    event_ids = [r.position_event_id for r in rows if r.position_event_id is not None]
    event_map: dict[int, str] = {}
    if event_ids:
        events = (
            db.query(PositionEvent.id, PositionEvent.public_id)
            .filter(
                PositionEvent.user_id == user_id,
                PositionEvent.id.in_(event_ids),
            )
            .all()
        )
        event_map = {eid: pub for eid, pub in events}
    return [
        serialize_research_link(
            row,
            position_public_id=position.public_id,
            event_public_id=event_map.get(row.position_event_id) if row.position_event_id else None,
        )
        for row in rows
    ]


def create_position_research_link(
    db: Session,
    *,
    user_id: int,
    position_public_id: str,
    payload: PositionResearchLinkCreate,
) -> PositionResearchLinkResponse:
    position = get_owned_truth_position(db, user_id, position_public_id)
    event_row: Optional[PositionEvent] = None
    if payload.position_event_public_id:
        event_row = get_owned_position_event(
            db, user_id, position.id, payload.position_event_public_id
        )
    brief_id = _validate_brief_id(payload.brief_id)
    meta = _resolve_brief_metadata(
        brief_id,
        fallback_date=payload.brief_date,
        fallback_coverage=payload.coverage_date,
        fallback_revision=payload.source_revision,
        fallback_title=payload.brief_title,
        fallback_archive_url=payload.archive_url,
        fallback_published_at=payload.published_at,
    )

    # Idempotent duplicate check for same position + event + brief + excerpt.
    existing = (
        db.query(PositionResearchLink)
        .filter(
            PositionResearchLink.user_id == user_id,
            PositionResearchLink.trading_position_id == position.id,
            PositionResearchLink.position_event_id == (event_row.id if event_row else None),
            PositionResearchLink.brief_id == brief_id,
            PositionResearchLink.excerpt == payload.excerpt,
        )
        .first()
    )
    if existing is not None:
        return serialize_research_link(
            existing,
            position_public_id=position.public_id,
            event_public_id=event_row.public_id if event_row else None,
        )

    now_utc = datetime.now(timezone.utc)
    target_trade_time = _utc(event_row.event_time if event_row else position.opened_at)
    timing_status, is_retroactive = classify_link_timing(
        published_at=meta["published_at"],
        target_trade_time=target_trade_time,
        linked_at=now_utc,
    )
    row = PositionResearchLink(
        user_id=user_id,
        trading_position_id=position.id,
        position_event_id=event_row.id if event_row else None,
        source_system="FINHUB",
        brief_id=meta["brief_id"],
        brief_date=meta["brief_date"],
        coverage_date=meta["coverage_date"],
        source_revision=meta["source_revision"],
        brief_title=meta["brief_title"],
        archive_url=meta["archive_url"],
        published_at=meta["published_at"],
        excerpt=payload.excerpt,
        locator=payload.locator,
        personal_plan=payload.personal_plan,
        timing_status=timing_status,
        is_plan_retroactive=bool(payload.personal_plan and is_retroactive),
        target_trade_time=target_trade_time,
        linked_at=now_utc,
        created_at=now_utc,
        updated_at=now_utc,
    )
    db.add(row)
    db.commit()
    db.refresh(row)
    return serialize_research_link(
        row,
        position_public_id=position.public_id,
        event_public_id=event_row.public_id if event_row else None,
    )


def update_position_research_link(
    db: Session,
    *,
    user_id: int,
    link_public_id: str,
    payload: PositionResearchLinkUpdate,
) -> PositionResearchLinkResponse:
    row = (
        db.query(PositionResearchLink)
        .filter(
            PositionResearchLink.user_id == user_id,
            PositionResearchLink.public_id == link_public_id,
        )
        .one_or_none()
    )
    if row is None:
        raise HTTPException(
            status_code=404,
            detail={"code": "RESEARCH_LINK_NOT_FOUND", "message": "研究关联不存在"},
        )
    now_utc = datetime.now(timezone.utc)
    if payload.excerpt is not None:
        row.excerpt = payload.excerpt
    if "locator" in payload.model_fields_set:
        row.locator = payload.locator or ""
    if "personal_plan" in payload.model_fields_set:
        row.personal_plan = payload.personal_plan or ""
        if not row.personal_plan:
            row.is_plan_retroactive = False
        elif now_utc > _utc(row.target_trade_time):
            row.is_plan_retroactive = True
    row.updated_at = now_utc
    db.commit()
    db.refresh(row)
    position = (
        db.query(TradingPosition.public_id)
        .filter(TradingPosition.id == row.trading_position_id, TradingPosition.user_id == user_id)
        .one()
    )
    event_pub: Optional[str] = None
    if row.position_event_id is not None:
        ev = (
            db.query(PositionEvent.public_id)
            .filter(PositionEvent.id == row.position_event_id, PositionEvent.user_id == user_id)
            .one_or_none()
        )
        event_pub = ev[0] if ev else None
    return serialize_research_link(
        row,
        position_public_id=position[0],
        event_public_id=event_pub,
    )


def delete_position_research_link(
    db: Session,
    *,
    user_id: int,
    link_public_id: str,
) -> None:
    row = (
        db.query(PositionResearchLink)
        .filter(
            PositionResearchLink.user_id == user_id,
            PositionResearchLink.public_id == link_public_id,
        )
        .one_or_none()
    )
    if row is None:
        raise HTTPException(
            status_code=404,
            detail={"code": "RESEARCH_LINK_NOT_FOUND", "message": "研究关联不存在"},
        )
    db.delete(row)
    db.commit()


def serialize_execution_check(row: ResearchExecutionCheck) -> ResearchExecutionCheckResponse:
    return ResearchExecutionCheckResponse(
        public_id=row.public_id,
        source_system="FINHUB",
        brief_id=row.brief_id,
        brief_date=row.brief_date,
        coverage_date=row.coverage_date,
        source_revision=row.source_revision,
        subject_label=row.subject_label,
        excerpt=row.excerpt,
        personal_plan=row.personal_plan,
        plan_timing=row.plan_timing,
        execution_status=row.execution_status,
        reflection_note=row.reflection_note,
        next_improvement=row.next_improvement,
        linked_position_public_ids=list(row.linked_position_public_ids or []),
        checked_at=_iso(row.checked_at) or "",
        created_at=_iso(row.created_at) or "",
        updated_at=_iso(row.updated_at) or "",
    )


def list_execution_checks(
    db: Session,
    *,
    user_id: int,
    brief_id: Optional[str] = None,
    limit: int = 50,
) -> list[ResearchExecutionCheckResponse]:
    query = db.query(ResearchExecutionCheck).filter(ResearchExecutionCheck.user_id == user_id)
    if brief_id:
        query = query.filter(ResearchExecutionCheck.brief_id == _validate_brief_id(brief_id))
    rows = (
        query.order_by(ResearchExecutionCheck.checked_at.desc(), ResearchExecutionCheck.id.desc())
        .limit(limit)
        .all()
    )
    return [serialize_execution_check(row) for row in rows]


def create_execution_check(
    db: Session,
    *,
    user_id: int,
    payload: ResearchExecutionCheckCreate,
) -> ResearchExecutionCheckResponse:
    brief_id = _validate_brief_id(payload.brief_id)
    linked_positions = verify_owned_position_public_ids(
        db, user_id, payload.linked_position_public_ids
    )
    meta = _resolve_brief_metadata(
        brief_id,
        fallback_date=payload.brief_date,
        fallback_coverage=payload.coverage_date,
        fallback_revision=payload.source_revision,
    )
    now_utc = datetime.now(timezone.utc)
    row = ResearchExecutionCheck(
        user_id=user_id,
        source_system="FINHUB",
        brief_id=meta["brief_id"],
        brief_date=meta["brief_date"],
        coverage_date=meta["coverage_date"],
        source_revision=meta["source_revision"],
        subject_label=payload.subject_label,
        excerpt=payload.excerpt,
        personal_plan=payload.personal_plan,
        plan_timing=payload.plan_timing,
        execution_status=payload.execution_status,
        reflection_note=payload.reflection_note,
        next_improvement=payload.next_improvement,
        linked_position_public_ids=linked_positions,
        checked_at=now_utc,
        created_at=now_utc,
        updated_at=now_utc,
    )
    db.add(row)
    db.commit()
    db.refresh(row)
    return serialize_execution_check(row)


def update_execution_check(
    db: Session,
    *,
    user_id: int,
    check_public_id: str,
    payload: ResearchExecutionCheckUpdate,
) -> ResearchExecutionCheckResponse:
    row = (
        db.query(ResearchExecutionCheck)
        .filter(
            ResearchExecutionCheck.user_id == user_id,
            ResearchExecutionCheck.public_id == check_public_id,
        )
        .one_or_none()
    )
    if row is None:
        raise HTTPException(
            status_code=404,
            detail={"code": "EXECUTION_CHECK_NOT_FOUND", "message": "盘后核对记录不存在"},
        )
    if "subject_label" in payload.model_fields_set:
        row.subject_label = payload.subject_label or ""
    if payload.excerpt is not None:
        row.excerpt = payload.excerpt
    if "personal_plan" in payload.model_fields_set:
        row.personal_plan = payload.personal_plan or ""
    if payload.plan_timing is not None:
        row.plan_timing = payload.plan_timing
    if payload.execution_status is not None:
        row.execution_status = payload.execution_status
    if "reflection_note" in payload.model_fields_set:
        row.reflection_note = payload.reflection_note or ""
    if "next_improvement" in payload.model_fields_set:
        row.next_improvement = payload.next_improvement or ""
    if payload.linked_position_public_ids is not None:
        row.linked_position_public_ids = verify_owned_position_public_ids(
            db, user_id, payload.linked_position_public_ids
        )
    row.updated_at = datetime.now(timezone.utc)
    db.commit()
    db.refresh(row)
    return serialize_execution_check(row)


def delete_execution_check(
    db: Session,
    *,
    user_id: int,
    check_public_id: str,
) -> None:
    row = (
        db.query(ResearchExecutionCheck)
        .filter(
            ResearchExecutionCheck.user_id == user_id,
            ResearchExecutionCheck.public_id == check_public_id,
        )
        .one_or_none()
    )
    if row is None:
        raise HTTPException(
            status_code=404,
            detail={"code": "EXECUTION_CHECK_NOT_FOUND", "message": "盘后核对记录不存在"},
        )
    db.delete(row)
    db.commit()


def _fmt_decimal(value: Optional[Decimal]) -> str:
    if value is None:
        return "未知"
    normalized = format(value.normalize(), "f")
    return normalized if "." not in normalized else normalized.rstrip("0").rstrip(".")


def build_cross_review_preview(
    db: Session,
    *,
    user_id: int,
    position_public_id: Optional[str] = None,
    check_public_id: Optional[str] = None,
) -> CrossReviewPreviewResponse:
    if not position_public_id and not check_public_id:
        raise HTTPException(
            status_code=422,
            detail={"code": "CROSS_REVIEW_TARGET_REQUIRED", "message": "请指定一笔交易或一条盘后核对记录"},
        )

    sections: list[str] = [
        "请作为独立、严格的投资复盘评审员，对以下脱敏交易与研究核对证据进行评估。",
        "重要原则：必须把「研究判断是否兑现」「本人执行是否符合事前计划」「最终盈亏结果」三者分开评价，禁止用盈亏倒推决策质量。",
    ]
    included_fields: list[str] = []
    evidence_refs: list[CrossReviewEvidenceRef] = []
    brief_ids_to_lookup: set[str] = set()

    position: Optional[TradingPosition] = None
    links: list[PositionResearchLink] = []
    check: Optional[ResearchExecutionCheck] = None

    if position_public_id:
        position = get_owned_truth_position(db, user_id, position_public_id)
        links = (
            db.query(PositionResearchLink)
            .filter(
                PositionResearchLink.user_id == user_id,
                PositionResearchLink.trading_position_id == position.id,
            )
            .order_by(PositionResearchLink.created_at.asc())
            .all()
        )
        for item in links:
            brief_ids_to_lookup.add(item.brief_id)

    if check_public_id:
        check = (
            db.query(ResearchExecutionCheck)
            .filter(
                ResearchExecutionCheck.user_id == user_id,
                ResearchExecutionCheck.public_id == check_public_id,
            )
            .one_or_none()
        )
        if check is None:
            raise HTTPException(
                status_code=404,
                detail={"code": "EXECUTION_CHECK_NOT_FOUND", "message": "盘后核对记录不存在"},
            )
        brief_ids_to_lookup.add(check.brief_id)

    # Fetch Finhub objective verdicts if feed is available (never blocks if offline).
    finhub_by_id = {}
    if brief_ids_to_lookup:
        feed = get_research_index()
        finhub_by_id = {b.id: b for b in feed.briefs if b.id in brief_ids_to_lookup}

    if position is not None:
        instrument = (
            db.query(TradeInstrument)
            .filter(TradeInstrument.id == position.instrument_id)
            .one_or_none()
        )
        asset = (
            db.query(AssetMaster)
            .filter(AssetMaster.id == instrument.asset_id)
            .one_or_none()
            if instrument is not None
            else None
        )
        symbol = (
            (asset.display_symbol if asset and asset.display_symbol else instrument.contract_symbol)
            if instrument
            else "未知标的"
        )
        market = (
            (asset.country_code or asset.asset_type)
            if asset is not None
            else "未知"
        )
        side = position.side.value if hasattr(position.side, "value") else str(position.side)
        status_str = position.status.value if hasattr(position.status, "value") else str(position.status)
        currency = position.base_currency
        remaining_qty = (position.quantity_opened or Decimal("0")) - (position.quantity_closed or Decimal("0"))

        events = (
            db.query(PositionEvent)
            .filter(
                PositionEvent.user_id == user_id,
                PositionEvent.position_id == position.id,
            )
            .order_by(PositionEvent.sequence_no.asc(), PositionEvent.id.asc())
            .all()
        )
        reversed_ids = {ev.reverses_event_id for ev in events if ev.reverses_event_id is not None}
        active_events = [
            ev for ev in events
            if ev.id not in reversed_ids and getattr(ev.event_type, "value", str(ev.event_type)) != "REVERSAL"
        ]

        included_fields.extend(["标的/市场/方向/状态", "脱敏成交事件流与费用", "开仓理由/失效条件/计划退出"])
        evidence_refs.append(
            CrossReviewEvidenceRef(
                kind="position",
                ref_id=position.public_id,
                label=f"{symbol} ({side} · {status_str})",
            )
        )

        lines = [
            "\n## 一、脱敏交易事实",
            f"- 标的：{symbol}（市场/类别：{market}，方向：{side}，状态：{status_str}，计价币种：{currency}）",
            f"- 开仓时间：{_iso(position.opened_at)}；平仓时间：{_iso(position.closed_at) or '尚未平仓'}",
            f"- 累计开仓数量：{_fmt_decimal(position.quantity_opened)}；当前剩余数量：{_fmt_decimal(remaining_qty)}；累计费用：{_fmt_decimal(position.total_fees)} {currency}",
            (
                f"- 已实现净盈亏：{_fmt_decimal(position.realized_pnl_net)} {currency}"
                if position.closed_at is not None or (position.realized_pnl_net is not None and position.realized_pnl_net != 0)
                else "- 已实现净盈亏：尚未平仓（不以未实现盈亏评判决策质量）"
            ),
        ]
        for ev in active_events[:12]:
            ev_type = getattr(ev.event_type, "value", str(ev.event_type))
            lines.append(
                f"- 事件 #{ev.sequence_no} [{ev_type}] {_iso(ev.event_time)}：数量 {_fmt_decimal(ev.quantity)} @ {_fmt_decimal(ev.price)}，费用 {_fmt_decimal(ev.fee_amount)}"
            )
            if ev.reason:
                lines.append(f"  - 操作理由：{ev.reason[:400]}")
            if ev.invalidation_rule:
                lines.append(f"  - 失效条件：{ev.invalidation_rule[:300]}")
            if ev.planned_exit_rule:
                lines.append(f"  - 计划退出：{ev.planned_exit_rule[:300]}")
            if ev.emotion or ev.confidence is not None:
                conf_label = f"{ev.confidence}/5" if ev.confidence is not None else "未填"
                lines.append(f"  - 情绪：{ev.emotion or '未填'}；本人信心：{conf_label}")
        sections.append("\n".join(lines))

        if links:
            included_fields.append("关联的 Finhub 研究片段与时序标记")
            link_lines = ["\n## 二、关联的 Finhub 研究片段（冻结原文）"]
            for idx, lk in enumerate(links[:6], start=1):
                evidence_refs.append(
                    CrossReviewEvidenceRef(
                        kind="research_link",
                        ref_id=lk.public_id,
                        label=f"{lk.brief_id} ({TIMING_STATUS_LABELS.get(lk.timing_status, lk.timing_status)})",
                    )
                )
                timing_label = TIMING_STATUS_LABELS.get(lk.timing_status, lk.timing_status)
                link_lines.append(
                    f"{idx}. 报告 `{lk.brief_id}`（北京 {lk.brief_date} / 美东覆盖 {lk.coverage_date or '未知'} · 时序：{timing_label}）"
                )
                link_lines.append(f"   - 选中原文片段：{lk.excerpt[:500]}")
                if lk.personal_plan:
                    plan_flag = "（事后补记）" if lk.is_plan_retroactive else "（事前计划）"
                    link_lines.append(f"   - 本人计划{plan_flag}：{lk.personal_plan[:400]}")
                brief_obj = finhub_by_id.get(lk.brief_id)
                if brief_obj and brief_obj.call:
                    c = brief_obj.call
                    link_lines.append(
                        f"   - Finhub 独立核对：{c.verdict_label}（研究置信度：{c.confidence_label}；核对日：{c.reviewed_at or '待核对'}）"
                    )
                    if c.review:
                        link_lines.append(f"   - Finhub 核对说明：{c.review[:400]}")
            sections.append("\n".join(link_lines))

    if check is not None:
        included_fields.append("盘后执行核对记录")
        evidence_refs.append(
            CrossReviewEvidenceRef(
                kind="execution_check",
                ref_id=check.public_id,
                label=f"{check.brief_id} · {EXECUTION_STATUS_LABELS.get(check.execution_status, check.execution_status)}",
            )
        )
        check_lines = [
            "\n## 盘后执行核对",
            f"- 对应报告：`{check.brief_id}`（北京 {check.brief_date} / 美东覆盖 {check.coverage_date or '未知'}）",
            f"- 核对标的/主题：{check.subject_label or '未指定'}",
            f"- 报告原判断/纪律片段：{check.excerpt[:600]}",
            f"- 本人计划（{'事前确认' if check.plan_timing == 'PRE_TRADE' else '事后补记'}）：{check.personal_plan or '未填写'}",
            f"- 实际执行判定：{EXECUTION_STATUS_LABELS.get(check.execution_status, check.execution_status)}",
            f"- 盘后自检说明：{check.reflection_note or '未填写'}",
            f"- 拟定下一次改进：{check.next_improvement or '未填写'}",
        ]
        brief_obj = finhub_by_id.get(check.brief_id)
        if brief_obj and brief_obj.call:
            c = brief_obj.call
            evidence_refs.append(
                CrossReviewEvidenceRef(
                    kind="research_brief",
                    ref_id=brief_obj.id,
                    label=f"Finhub {c.verdict_label}",
                )
            )
            check_lines.append(
                f"- Finhub 客观核对：{c.verdict_label}（研究置信度：{c.confidence_label}；核对日：{c.reviewed_at or '待核对'}）"
            )
            if c.review:
                check_lines.append(f"- Finhub 核对说明：{c.review[:400]}")
        sections.append("\n".join(check_lines))

    sections.append(
        "\n## 请按以下 4 点输出简洁犀利的复盘评审：\n"
        "1. **研究判断 vs 实际执行拆解**：分别评价事前依据是否充分、实际操作是否遵守纪律（明确指出事后补记或证据不足之处）。\n"
        "2. **核心盲点或偏离原因**：指出可能存在的情绪追高、破位犹豫、过度自信或事后合理化。\n"
        "3. **反方质询**：提出 1–2 个最尖锐的反问，帮我检验是否真有纪律依据。\n"
        "4. **下一次可验证改进**：只给 1 条能在下一笔交易/下周复盘时客观打勾检验的具体规则。"
    )

    prompt_text = "\n".join(sections).strip()
    if len(prompt_text) > 7600:
        prompt_text = prompt_text[:7560] + "\n\n（超出长度部分已截断）"

    return CrossReviewPreviewResponse(
        prompt_text=prompt_text,
        included_fields=list(dict.fromkeys(included_fields)),
        excluded_fields=list(EXCLUDED_SENSITIVE_FIELDS),
        evidence_refs=evidence_refs,
    )
