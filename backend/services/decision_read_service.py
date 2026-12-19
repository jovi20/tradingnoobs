"""Pure read-only queries, summaries, mirror, and export for PJ-006 decision journal."""
from __future__ import annotations

from collections import defaultdict
from datetime import date, datetime, timedelta, timezone
from decimal import Decimal
import hashlib
import json
from zoneinfo import ZoneInfo

from sqlalchemy import exists, func, select
from sqlalchemy.orm import Session, aliased

from decision_schemas import (
    DecisionExport,
    DecisionExportCounts,
    DecisionImpulseExportOut,
    ImpulseDetail,
    ImpulseDisplayState,
    ImpulseFilterStatus,
    ImpulseSummary,
    ImpulseVersionOut,
    ImprovementOut,
    ImprovementVersionOut,
    ImprovementsListOut,
    ManualPriceOut,
    Market,
    MirrorOut,
    PriceEvaluationOut,
    PriceOutcomeSummary,
    ReviewCounts,
    SeenPrice,
    TradeCandidateOut,
    TradeLinkInactiveReason,
    TradeLinkOut,
    TradeRef,
    WeekBoundsOut,
    WeeklyCheckDetail,
    WeeklyCheckVersionOut,
    WeeklyCurrentOut,
    WeeklyFinhubCheckOut,
    WeeklyHistoryItemOut,
    WeeklyImpulsesSummaryOut,
    WeeklyJournalEntryOut,
    WeeklyOpenPositionOut,
    WeeklyQuickEligibilityOut,
    WeeklyTradeItemOut,
    WeeklyUnbookedOut,
)
from models import (
    AssetMaster,
    DecisionImpulse,
    DecisionImpulseTradeLink,
    DecisionImpulseVersion,
    DecisionManualPrice,
    DecisionPriceEvaluation,
    ImprovementItem,
    ImprovementItemVersion,
    JournalEntry,
    PositionEvent,
    PositionEventType,
    ResearchExecutionCheck,
    TradeInstrument,
    TradingAccount,
    TradingPosition,
    TradingPositionStatus,
    User,
    WeeklyCheck,
    WeeklyCheckVersion,
)
from services.account_valuation_read_service import get_account_valuation_overview
from services.capability_service import is_effective_capability_enabled
from services.timezone_service import normalize_iana_timezone, normalize_user_datetime_to_utc
from services.trading_position_write_service import TRADE_EVENT_TYPES

MIN_SAMPLE_FOR_RATIO = 10
UNBOOKED_FIXED_NOTE = "港股、期权、USDT 成交尚未入账"
FLAT_THRESHOLD = Decimal("0.005")
DECISION_PRICE_EVIDENCE_CAPABILITY = "DECISION_PRICE_EVIDENCE"


def utc_now() -> datetime:
    return datetime.now(timezone.utc)


def utc(value: datetime) -> datetime:
    if value.tzinfo is None:
        return value.replace(tzinfo=timezone.utc)
    return value.astimezone(timezone.utc)


def read_user_timezone(user: User) -> str:
    try:
        return normalize_iana_timezone(user.timezone)
    except ValueError:
        return "UTC"


def week_window_for_date(week_start: date, timezone_name: str) -> WeekBoundsOut:
    tz_name = normalize_iana_timezone(timezone_name)
    zone = ZoneInfo(tz_name)
    next_week_start = week_start + timedelta(days=7)
    start_local = datetime(
        week_start.year,
        week_start.month,
        week_start.day,
        0,
        0,
        0,
        tzinfo=zone,
    )
    end_local = datetime(
        next_week_start.year,
        next_week_start.month,
        next_week_start.day,
        0,
        0,
        0,
        tzinfo=zone,
    )
    return WeekBoundsOut(
        week_start=week_start,
        timezone=tz_name,
        starts_at=start_local.astimezone(timezone.utc),
        ends_at=end_local.astimezone(timezone.utc),
    )


def compute_week_window(now: datetime, timezone_name: str) -> WeekBoundsOut:
    tz_name = normalize_iana_timezone(timezone_name)
    zone = ZoneInfo(tz_name)
    local_today = utc(now).astimezone(zone).date()
    week_start = local_today - timedelta(days=local_today.weekday())
    return week_window_for_date(week_start, tz_name)


def active_trade_events_query(db: Session, *, user_id: int):
    """Batch SQL equivalent of trading_position_write_service._active_trade_events plus owner chain."""
    reversal = aliased(PositionEvent)
    return (
        db.query(
            PositionEvent,
            TradingPosition,
            TradingAccount,
            TradeInstrument,
            AssetMaster,
        )
        .join(TradingPosition, PositionEvent.position_id == TradingPosition.id)
        .join(TradingAccount, PositionEvent.account_id == TradingAccount.id)
        .join(TradeInstrument, PositionEvent.instrument_id == TradeInstrument.id)
        .join(AssetMaster, TradeInstrument.asset_id == AssetMaster.id)
        .filter(
            PositionEvent.user_id == user_id,
            TradingPosition.user_id == user_id,
            TradingAccount.user_id == user_id,
            PositionEvent.account_id == TradingPosition.account_id,
            PositionEvent.instrument_id == TradingPosition.instrument_id,
            PositionEvent.event_type.in_(TRADE_EVENT_TYPES),
            TradingPosition.status != TradingPositionStatus.VOID,
            TradingPosition.deleted_at.is_(None),
            ~exists(
                select(1).where(
                    reversal.position_id == PositionEvent.position_id,
                    reversal.event_type == PositionEventType.REVERSAL,
                    reversal.reverses_event_id == PositionEvent.id,
                )
            ),
        )
    )


def _asset_display_symbol(asset: AssetMaster, instrument: TradeInstrument) -> str:
    raw = asset.display_symbol or instrument.contract_symbol or ""
    return raw.strip().upper()


def _asset_resolved_market(asset: AssetMaster) -> str | None:
    if isinstance(asset.metadata_json, dict):
        identity = asset.metadata_json.get("journal_identity_v1")
        if isinstance(identity, dict) and isinstance(identity.get("market"), str):
            return identity["market"].strip().upper()
    if asset.country_code:
        return asset.country_code.strip().upper()
    asset_type = (asset.asset_type or "").strip().upper()
    if asset_type == "CRYPTO":
        return "CRYPTO"
    canonical = (asset.canonical_code or "").strip().upper()
    if canonical.startswith("US:"):
        return "US"
    if canonical.startswith("HK:"):
        return "HK"
    if asset_type in {"STOCK", "FUND", "EQUITY"} and (asset.quote_currency or "").strip().upper() == "USD":
        return "US"
    return None


def _asset_matches_decision_market(asset: AssetMaster, market: Market) -> bool:
    if market in ("HK", "OTHER"):
        return False
    asset_type = (asset.asset_type or "").strip().upper()
    if market == "CRYPTO":
        return asset_type == "CRYPTO"
    if market == "US":
        return asset_type in {"STOCK", "FUND", "EQUITY"} and _asset_resolved_market(asset) == "US"
    return False


def _enum_str(value: object) -> str:
    return value.value if hasattr(value, "value") else str(value)


def _evaluate_trade_links(
    db: Session,
    *,
    user_id: int,
    links: list[DecisionImpulseTradeLink],
    version_symbol_by_version_id: dict[int, str],
) -> dict[int, list[TradeLinkOut]]:
    if not links:
        return {}

    event_public_ids = sorted({link.position_event_public_id for link in links})
    rows = (
        db.query(PositionEvent, TradingPosition, TradingAccount, TradeInstrument, AssetMaster)
        .join(TradingPosition, PositionEvent.position_id == TradingPosition.id)
        .join(TradingAccount, PositionEvent.account_id == TradingAccount.id)
        .join(TradeInstrument, PositionEvent.instrument_id == TradeInstrument.id)
        .join(AssetMaster, TradeInstrument.asset_id == AssetMaster.id)
        .filter(
            PositionEvent.public_id.in_(event_public_ids),
            PositionEvent.user_id == user_id,
            TradingPosition.user_id == user_id,
            TradingAccount.user_id == user_id,
            PositionEvent.account_id == TradingPosition.account_id,
            PositionEvent.instrument_id == TradingPosition.instrument_id,
        )
        .all()
    )
    event_by_public_id: dict[str, tuple[PositionEvent, TradingPosition, TradeInstrument, AssetMaster]] = {}
    event_ids: list[int] = []
    for event, position, _account, instrument, asset in rows:
        event_by_public_id[event.public_id] = (event, position, instrument, asset)
        event_ids.append(event.id)

    reversed_ids: set[int] = set()
    if event_ids:
        rev_rows = (
            db.query(PositionEvent.reverses_event_id, PositionEvent.position_id)
            .filter(
                PositionEvent.event_type == PositionEventType.REVERSAL,
                PositionEvent.reverses_event_id.in_(event_ids),
            )
            .all()
        )
        event_position_by_id = {event.id: event.position_id for event, _p, _i, _a in event_by_public_id.values()}
        for rev_target_id, rev_position_id in rev_rows:
            if rev_target_id is not None and event_position_by_id.get(rev_target_id) == rev_position_id:
                reversed_ids.add(rev_target_id)

    grouped: dict[int, list[TradeLinkOut]] = defaultdict(list)
    for link in sorted(links, key=lambda item: item.id):
        found = event_by_public_id.get(link.position_event_public_id)
        version_symbol = version_symbol_by_version_id.get(link.impulse_version_id, "").upper()
        active = False
        inactive_reason: TradeLinkInactiveReason | None = None
        symbol_matches = False
        if found is None:
            inactive_reason = "MISSING"
        else:
            event, position, instrument, asset = found
            symbol_matches = _asset_display_symbol(asset, instrument) == version_symbol
            if position.status == TradingPositionStatus.VOID or position.deleted_at is not None:
                inactive_reason = "POSITION_VOID"
            elif event.id in reversed_ids:
                inactive_reason = "REVERSED"
            elif event.event_type not in TRADE_EVENT_TYPES:
                inactive_reason = "MISSING"
            else:
                active = True
        grouped[link.impulse_version_id].append(
            TradeLinkOut(
                position_event_public_id=link.position_event_public_id,
                trading_position_public_id=link.trading_position_public_id,
                account_public_id=link.account_public_id,
                event_type=link.event_type_at_link,
                event_time=utc(link.event_time_at_link),
                active=active,
                inactive_reason=inactive_reason,
                symbol_matches=symbol_matches,
            )
        )
    return grouped


def _serialize_seen_price(version: DecisionImpulseVersion) -> SeenPrice | None:
    if version.seen_price is None or version.seen_price_currency is None:
        return None
    return SeenPrice(
        price=version.seen_price,
        currency=version.seen_price_currency,
        source=version.seen_price_source,
    )


def derive_impulse_display_state(
    current: DecisionImpulseVersion,
    current_links: list[TradeLinkOut],
    *,
    now: datetime,
) -> ImpulseDisplayState:
    if current.status == "OPEN":
        return "COOLING" if utc(now) < utc(current.cooldown_until) else "AWAITING_REVIEW"
    if current.status == "EXECUTED":
        return "EXECUTED" if any(link.active for link in current_links) else "EXECUTED_LINK_INACTIVE"
    return current.status  # type: ignore[return-value]


def derive_is_late_reviewed(versions: list[DecisionImpulseVersion]) -> bool:
    if not versions:
        return False
    current = versions[-1]
    if current.status in {"OPEN", "ARCHIVED_UNREVIEWED", "WITHDRAWN"}:
        return False
    for version in versions:
        if version.change_kind == "REVIEW":
            return False
        if version.change_kind == "ARCHIVE_UNREVIEWED":
            return True
    return False


def derive_reviewed_before_cooldown_end(
    versions: list[DecisionImpulseVersion],
    current_links: list[TradeLinkOut],
) -> bool | None:
    if not versions:
        return None
    current = versions[-1]
    if current.status in {"OPEN", "ARCHIVED_UNREVIEWED", "WITHDRAWN"}:
        return None

    first_review_idx: int | None = None
    for idx, version in enumerate(versions):
        if version.change_kind in {"REVIEW", "REVISE_REVIEW"}:
            first_review_idx = idx
            break
    if first_review_idx is None or first_review_idx == 0:
        return None

    first_review = versions[first_review_idx]
    baseline_version = versions[first_review_idx - 1]
    baseline_cooldown = utc(baseline_version.cooldown_until)

    if current.status == "EXECUTED":
        active_links = [link for link in current_links if link.active]
        if not active_links:
            return False
        return any(utc(link.event_time) < baseline_cooldown for link in active_links)
    if current.status in {"EXECUTED_PENDING_LINK", "ABANDONED"}:
        return utc(first_review.created_at) < baseline_cooldown
    return None


def _serialize_impulse_version(
    version: DecisionImpulseVersion,
    links: list[TradeLinkOut],
) -> ImpulseVersionOut:
    return ImpulseVersionOut(
        public_id=version.public_id,
        version_no=version.version_no,
        change_kind=version.change_kind,
        reason=version.reason,
        symbol=version.symbol,
        market=version.market,
        intended_action=version.intended_action,
        trigger_type=version.trigger_type,
        trigger_note=version.trigger_note,
        intent_note=version.intent_note,
        seen_price=_serialize_seen_price(version),
        cooldown_until=utc(version.cooldown_until),
        status=version.status,
        judgement=version.review_judgement,
        review_note=version.review_note,
        pending_link_note=version.pending_link_note,
        links=links,
        recorded_at=utc(version.created_at),
    )


def _serialize_manual_prices(
    rows: list[DecisionManualPrice],
    *,
    impulse_public_id_by_id: dict[int, str],
    evaluation_public_id_by_id: dict[int, str],
) -> list[ManualPriceOut]:
    by_id = {row.id: row for row in rows}
    child_by_parent_id = {
        row.revision_of_id: row
        for row in rows
        if row.revision_of_id is not None
    }
    output: list[ManualPriceOut] = []
    for row in sorted(rows, key=lambda item: item.id):
        parent = by_id.get(row.revision_of_id) if row.revision_of_id is not None else None
        child = child_by_parent_id.get(row.id)
        output.append(
            ManualPriceOut(
                public_id=row.public_id,
                impulse_public_id=impulse_public_id_by_id[row.impulse_id],
                kind=row.kind,
                observed_date=row.observed_date,
                price=row.price,
                currency=row.currency,
                touch_result=row.touch_result,
                evaluation_public_id=(
                    evaluation_public_id_by_id.get(row.evaluation_id)
                    if row.evaluation_id is not None
                    else None
                ),
                source_note=row.source_note,
                revision_of=parent.public_id if parent is not None else None,
                superseded_by=child.public_id if child is not None else None,
                reason=row.reason,
                withdrawn=bool(row.withdrawn),
                recorded_at=utc(row.created_at),
            )
        )
    return output


def _load_owned_impulses_bundle(
    db: Session,
    *,
    user_id: int,
    impulse_ids: list[int] | None = None,
) -> tuple[
    list[DecisionImpulse],
    dict[int, list[DecisionImpulseVersion]],
    dict[int, list[TradeLinkOut]],
]:
    head_query = db.query(DecisionImpulse).filter(DecisionImpulse.user_id == user_id)
    if impulse_ids is not None:
        if not impulse_ids:
            return [], {}, {}
        head_query = head_query.filter(DecisionImpulse.id.in_(impulse_ids))
    heads = head_query.order_by(DecisionImpulse.occurred_at.desc(), DecisionImpulse.id.desc()).all()
    if not heads:
        return [], {}, {}

    head_ids = [head.id for head in heads]
    version_rows = (
        db.query(DecisionImpulseVersion)
        .filter(
            DecisionImpulseVersion.user_id == user_id,
            DecisionImpulseVersion.impulse_id.in_(head_ids),
        )
        .order_by(DecisionImpulseVersion.impulse_id.asc(), DecisionImpulseVersion.version_no.asc())
        .all()
    )
    versions_by_impulse: dict[int, list[DecisionImpulseVersion]] = defaultdict(list)
    version_symbol_by_id: dict[int, str] = {}
    for ver in version_rows:
        versions_by_impulse[ver.impulse_id].append(ver)
        version_symbol_by_id[ver.id] = ver.symbol

    version_ids = list(version_symbol_by_id.keys())
    links = (
        db.query(DecisionImpulseTradeLink)
        .filter(
            DecisionImpulseTradeLink.user_id == user_id,
            DecisionImpulseTradeLink.impulse_version_id.in_(version_ids),
        )
        .order_by(DecisionImpulseTradeLink.id.asc())
        .all()
        if version_ids
        else []
    )
    links_by_version = _evaluate_trade_links(
        db,
        user_id=user_id,
        links=links,
        version_symbol_by_version_id=version_symbol_by_id,
    )
    return heads, versions_by_impulse, links_by_version


def _build_impulse_summary(
    head: DecisionImpulse,
    versions: list[DecisionImpulseVersion],
    links_by_version: dict[int, list[TradeLinkOut]],
    *,
    now: datetime,
) -> ImpulseSummary:
    current = versions[-1]
    current_links = links_by_version.get(current.id, [])
    display_state = derive_impulse_display_state(current, current_links, now=now)
    is_late = derive_is_late_reviewed(versions)
    reviewed_before = derive_reviewed_before_cooldown_end(versions, current_links)
    return ImpulseSummary(
        public_id=head.public_id,
        entry_mode=head.entry_mode,
        backfill_reason=head.backfill_reason,
        occurred_at=utc(head.occurred_at),
        recorded_at=utc(head.created_at),
        contrarian_answer=head.contrarian_answer,
        version_no=current.version_no,
        symbol=current.symbol,
        market=current.market,
        intended_action=current.intended_action,
        trigger_type=current.trigger_type,
        trigger_note=current.trigger_note,
        intent_note=current.intent_note,
        seen_price=_serialize_seen_price(current),
        cooldown_until=utc(current.cooldown_until),
        status=current.status,
        display_state=display_state,
        judgement=current.review_judgement,
        review_note=current.review_note,
        pending_link_note=current.pending_link_note,
        link_count=len(current_links),
        active_link_count=sum(1 for link in current_links if link.active),
        reviewed_before_cooldown_end=reviewed_before,
        is_late_reviewed=is_late,
    )


def get_impulse_detail(
    db: Session,
    *,
    user_id: int,
    impulse_public_id: str,
    now: datetime | None = None,
) -> ImpulseDetail | None:
    current_time = utc(now) if now is not None else utc_now()
    head = (
        db.query(DecisionImpulse)
        .filter(
            DecisionImpulse.user_id == user_id,
            DecisionImpulse.public_id == impulse_public_id,
        )
        .first()
    )
    if head is None:
        return None
    _, versions_by_impulse, links_by_version = _load_owned_impulses_bundle(
        db,
        user_id=user_id,
        impulse_ids=[head.id],
    )
    versions = versions_by_impulse.get(head.id, [])
    if not versions:
        return None
    version_outs = [
        _serialize_impulse_version(ver, links_by_version.get(ver.id, []))
        for ver in versions
    ]
    current = versions[-1]
    current_links = links_by_version.get(current.id, [])
    display_state = derive_impulse_display_state(current, current_links, now=current_time)
    is_late = derive_is_late_reviewed(versions)
    reviewed_before = derive_reviewed_before_cooldown_end(versions, current_links)

    manual_rows = (
        db.query(DecisionManualPrice)
        .filter(
            DecisionManualPrice.user_id == user_id,
            DecisionManualPrice.impulse_id == head.id,
        )
        .order_by(DecisionManualPrice.id.asc())
        .all()
    )
    eval_ids = sorted({row.evaluation_id for row in manual_rows if row.evaluation_id is not None})
    eval_public_id_by_id = (
        {
            row_id: pub_id
            for row_id, pub_id in db.query(
                DecisionPriceEvaluation.id,
                DecisionPriceEvaluation.public_id,
            )
            .filter(
                DecisionPriceEvaluation.user_id == user_id,
                DecisionPriceEvaluation.id.in_(eval_ids),
            )
            .all()
        }
        if eval_ids
        else {}
    )
    manual_prices = _serialize_manual_prices(
        manual_rows,
        impulse_public_id_by_id={head.id: head.public_id},
        evaluation_public_id_by_id=eval_public_id_by_id,
    )
    return ImpulseDetail(
        public_id=head.public_id,
        entry_mode=head.entry_mode,
        backfill_reason=head.backfill_reason,
        occurred_at=utc(head.occurred_at),
        recorded_at=utc(head.created_at),
        contrarian_answer=head.contrarian_answer,
        current=version_outs[-1],
        versions=version_outs,
        display_state=display_state,
        reviewed_before_cooldown_end=reviewed_before,
        is_late_reviewed=is_late,
        manual_prices=manual_prices,
    )


def list_impulses(
    db: Session,
    *,
    user: User,
    status_filter: ImpulseFilterStatus | None = None,
    symbol: str | None = None,
    market: Market | None = None,
    before: datetime | None = None,
    limit: int = 20,
    now: datetime | None = None,
) -> list[ImpulseSummary]:
    current_time = utc(now) if now is not None else utc_now()
    normalized_symbol = symbol.strip().upper() if symbol and symbol.strip() else None
    before_utc = (
        normalize_user_datetime_to_utc(before, timezone_name=read_user_timezone(user))
        if before is not None
        else None
    )

    heads, versions_by_impulse, links_by_version = _load_owned_impulses_bundle(
        db,
        user_id=user.id,
    )
    results: list[ImpulseSummary] = []
    for head in heads:
        if before_utc is not None and utc(head.occurred_at) >= before_utc:
            continue
        versions = versions_by_impulse.get(head.id)
        if not versions:
            continue
        summary = _build_impulse_summary(head, versions, links_by_version, now=current_time)
        if normalized_symbol is not None and summary.symbol != normalized_symbol:
            continue
        if market is not None and summary.market != market:
            continue
        if status_filter is not None:
            if status_filter in {"COOLING", "AWAITING_REVIEW", "EXECUTED_LINK_INACTIVE"}:
                if summary.display_state != status_filter:
                    continue
            elif summary.status != status_filter:
                continue
        results.append(summary)
        if len(results) >= limit:
            break
    return results


def list_trade_candidates(
    db: Session,
    *,
    user: User,
    symbol: str | None = None,
    market: Market | None = None,
    since: datetime | None = None,
    limit: int = 20,
) -> list[TradeCandidateOut]:
    if market in ("HK", "OTHER"):
        return []
    normalized_symbol = symbol.strip().upper() if symbol and symbol.strip() else None
    since_utc = (
        normalize_user_datetime_to_utc(since, timezone_name=read_user_timezone(user))
        if since is not None
        else None
    )
    query = active_trade_events_query(db, user_id=user.id)
    if normalized_symbol is not None:
        query = query.filter(func.upper(AssetMaster.display_symbol) == normalized_symbol)
    if since_utc is not None:
        query = query.filter(PositionEvent.event_time >= since_utc)

    rows = query.order_by(PositionEvent.event_time.desc(), PositionEvent.id.desc()).all()
    output: list[TradeCandidateOut] = []
    for event, position, account, instrument, asset in rows:
        if market is not None and not _asset_matches_decision_market(asset, market):
            continue
        output.append(
            TradeCandidateOut(
                position_event_public_id=event.public_id,
                trading_position_public_id=position.public_id,
                account_public_id=account.public_id,
                account_name=account.name,
                symbol=_asset_display_symbol(asset, instrument),
                event_type=_enum_str(event.event_type),
                event_time=utc(event.event_time),
                quantity=Decimal(event.quantity) if event.quantity is not None else Decimal("0"),
                price=Decimal(event.price) if event.price is not None else Decimal("0"),
                currency=(event.currency or position.base_currency or account.currency or "USD").upper(),
            )
        )
        if len(output) >= limit:
            break
    return output


def list_improvements(db: Session, *, user_id: int) -> ImprovementsListOut:
    heads = (
        db.query(ImprovementItem)
        .join(
            WeeklyCheck,
            (ImprovementItem.origin_weekly_check_id == WeeklyCheck.id)
            & (WeeklyCheck.user_id == user_id),
        )
        .filter(ImprovementItem.user_id == user_id)
        .order_by(ImprovementItem.id.desc())
        .all()
    )
    if not heads:
        return ImprovementsListOut(active=None, history=[])

    check_public_ids = {
        check_id: check_public_id
        for check_id, check_public_id in db.query(WeeklyCheck.id, WeeklyCheck.public_id)
        .filter(
            WeeklyCheck.user_id == user_id,
            WeeklyCheck.id.in_([item.origin_weekly_check_id for item in heads]),
        )
        .all()
    }
    item_public_id_by_id = {item.id: item.public_id for item in heads}
    versions = (
        db.query(ImprovementItemVersion)
        .filter(
            ImprovementItemVersion.user_id == user_id,
            ImprovementItemVersion.improvement_item_id.in_(list(item_public_id_by_id.keys())),
        )
        .order_by(
            ImprovementItemVersion.improvement_item_id.asc(),
            ImprovementItemVersion.version_no.asc(),
        )
        .all()
    )
    versions_by_item: dict[int, list[ImprovementItemVersion]] = defaultdict(list)
    for ver in versions:
        versions_by_item[ver.improvement_item_id].append(ver)

    history: list[ImprovementOut] = []
    active_item: ImprovementOut | None = None
    for item in heads:
        item_versions = versions_by_item.get(item.id, [])
        if not item_versions:
            continue
        version_outs = [
            ImprovementVersionOut(
                public_id=ver.public_id,
                version_no=ver.version_no,
                change_kind=ver.change_kind,
                status=ver.status,
                text=ver.text,
                reason=ver.reason,
                superseded_by_public_id=(
                    item_public_id_by_id.get(ver.superseded_by_id)
                    if ver.superseded_by_id is not None
                    else None
                ),
                recorded_at=utc(ver.created_at),
            )
            for ver in item_versions
        ]
        serialized = ImprovementOut(
            public_id=item.public_id,
            origin_weekly_check_public_id=check_public_ids[item.origin_weekly_check_id],
            recorded_at=utc(item.created_at),
            current=version_outs[-1],
            versions=version_outs,
        )
        history.append(serialized)
        if serialized.current.status == "ACTIVE" and active_item is None:
            active_item = serialized

    return ImprovementsListOut(active=active_item, history=history)


def get_improvement_detail(
    db: Session,
    *,
    user_id: int,
    improvement_public_id: str,
) -> ImprovementOut | None:
    listed = list_improvements(db, user_id=user_id)
    return next(
        (item for item in listed.history if item.public_id == improvement_public_id),
        None,
    )


def _manual_outcome_for_impulse(
    head: DecisionImpulse,
    current: DecisionImpulseVersion,
    active_observations: list[DecisionManualPrice],
    *,
    days: int,
    user_tz_name: str,
) -> str | None:
    if not active_observations:
        return None
    if current.market == "US":
        base_day = utc(head.occurred_at).astimezone(ZoneInfo("America/New_York")).date()
    elif current.market == "CRYPTO":
        base_day = utc(head.occurred_at).date()
    else:
        base_day = utc(head.occurred_at).astimezone(ZoneInfo(user_tz_name)).date()

    lower_exclusive = base_day if days == 7 else base_day + timedelta(days=7)
    upper_inclusive = base_day + timedelta(days=days)
    candidates = [
        row
        for row in active_observations
        if lower_exclusive < row.observed_date <= upper_inclusive
    ]
    if not candidates:
        return None
    chosen = max(candidates, key=lambda row: (row.observed_date, row.id))
    if (
        current.seen_price is None
        or current.seen_price_currency is None
        or chosen.price is None
        or chosen.currency != current.seen_price_currency
    ):
        return "UNKNOWN"
    ref_price = Decimal(current.seen_price)
    obs_price = Decimal(chosen.price)
    if ref_price <= 0:
        return "UNKNOWN"
    pct_change = (obs_price - ref_price) / ref_price
    if abs(pct_change) <= FLAT_THRESHOLD:
        return "FLAT"
    return "UP" if pct_change > 0 else "DOWN"


def _compute_mirror_price_outcomes(
    db: Session,
    *,
    user: User,
    abandoned_pairs: list[tuple[DecisionImpulse, DecisionImpulseVersion]],
    user_tz_name: str,
) -> list[PriceOutcomeSummary] | None:
    if not abandoned_pairs:
        return None

    impulse_ids = [head.id for head, _ver in abandoned_pairs]
    price_evidence_enabled = is_effective_capability_enabled(
        db,
        DECISION_PRICE_EVIDENCE_CAPABILITY,
        actor_key=user.public_id,
    )

    latest_sys_eval: dict[tuple[int, str], DecisionPriceEvaluation] = {}
    if price_evidence_enabled:
        eval_rows = (
            db.query(DecisionPriceEvaluation)
            .filter(
                DecisionPriceEvaluation.user_id == user.id,
                DecisionPriceEvaluation.impulse_id.in_(impulse_ids),
                DecisionPriceEvaluation.kind.in_(("OUTCOME_7D", "OUTCOME_30D")),
            )
            .order_by(DecisionPriceEvaluation.id.asc())
            .all()
        )
        for row in eval_rows:
            latest_sys_eval[(row.impulse_id, row.kind)] = row

    manual_rows = (
        db.query(DecisionManualPrice)
        .filter(
            DecisionManualPrice.user_id == user.id,
            DecisionManualPrice.impulse_id.in_(impulse_ids),
        )
        .order_by(DecisionManualPrice.id.asc())
        .all()
    )
    superseded_ids = {
        row.revision_of_id
        for row in manual_rows
        if row.revision_of_id is not None
    }
    active_obs_by_impulse: dict[int, list[DecisionManualPrice]] = defaultdict(list)
    for row in manual_rows:
        if (
            row.id not in superseded_ids
            and not row.withdrawn
            and row.kind == "PRICE_OBSERVATION"
        ):
            active_obs_by_impulse[row.impulse_id].append(row)

    summaries: list[PriceOutcomeSummary] = []
    any_samples = False
    for days, kind in ((7, "OUTCOME_7D"), (30, "OUTCOME_30D")):
        up = down = flat = unknown = manual_count = 0
        for head, current in abandoned_pairs:
            sys_row = latest_sys_eval.get((head.id, kind)) if price_evidence_enabled else None
            manual_result = _manual_outcome_for_impulse(
                head,
                current,
                active_obs_by_impulse.get(head.id, []),
                days=days,
                user_tz_name=user_tz_name,
            )
            chosen_result: str | None = None
            is_manual = False
            if sys_row is not None and sys_row.result in {"UP", "DOWN", "FLAT"}:
                chosen_result = sys_row.result
            elif manual_result is not None:
                chosen_result = manual_result
                is_manual = True
            elif sys_row is not None:
                chosen_result = "UNKNOWN"

            if chosen_result is None:
                continue
            if chosen_result == "UP":
                up += 1
            elif chosen_result == "DOWN":
                down += 1
            elif chosen_result == "FLAT":
                flat += 1
            else:
                unknown += 1
            if is_manual:
                manual_count += 1

        sample_count = up + down + flat + unknown
        if sample_count > 0:
            any_samples = True
        known = up + down + flat
        ratios = (
            {
                "up": round(up / known, 4),
                "down": round(down / known, 4),
                "flat": round(flat / known, 4),
            }
            if known >= MIN_SAMPLE_FOR_RATIO
            else None
        )
        summaries.append(
            PriceOutcomeSummary(
                days=days,
                sample_count=sample_count,
                up=up,
                down=down,
                flat=flat,
                unknown=unknown,
                ratios=ratios,
                manual_count=manual_count,
            )
        )

    return summaries if any_samples else None


def get_decision_mirror(
    db: Session,
    *,
    user: User,
    symbol: str,
    market: Market,
    now: datetime | None = None,
) -> MirrorOut:
    current_time = utc(now) if now is not None else utc_now()
    normalized_symbol = symbol.strip().upper()
    heads, versions_by_impulse, links_by_version = _load_owned_impulses_bundle(
        db,
        user_id=user.id,
    )

    matching_summaries: list[ImpulseSummary] = []
    abandoned_pairs: list[tuple[DecisionImpulse, DecisionImpulseVersion]] = []
    abandoned = executed = executed_link_inactive = executed_pending_link = 0
    unreviewed = late_reviewed = executed_during_cooldown = 0

    for head in heads:
        versions = versions_by_impulse.get(head.id)
        if not versions:
            continue
        current = versions[-1]
        if current.status == "WITHDRAWN":
            continue
        if current.symbol != normalized_symbol or current.market != market:
            continue
        summary = _build_impulse_summary(head, versions, links_by_version, now=current_time)
        matching_summaries.append(summary)

        if summary.display_state == "EXECUTED_LINK_INACTIVE":
            executed_link_inactive += 1
        elif summary.is_late_reviewed:
            late_reviewed += 1
        elif summary.display_state == "ABANDONED":
            abandoned += 1
        elif summary.display_state == "EXECUTED":
            executed += 1
        elif summary.display_state == "EXECUTED_PENDING_LINK":
            executed_pending_link += 1
        elif summary.display_state in {"ARCHIVED_UNREVIEWED", "AWAITING_REVIEW"}:
            unreviewed += 1

        if (
            summary.display_state in {"EXECUTED", "EXECUTED_PENDING_LINK"}
            and summary.reviewed_before_cooldown_end is True
        ):
            executed_during_cooldown += 1

        if current.status == "ABANDONED":
            abandoned_pairs.append((head, current))

    reviewed_total = abandoned + executed + executed_pending_link
    ratios = (
        {
            "abandoned": round(abandoned / reviewed_total, 4),
            "executed": round(executed / reviewed_total, 4),
            "executed_pending_link": round(executed_pending_link / reviewed_total, 4),
        }
        if reviewed_total >= MIN_SAMPLE_FOR_RATIO
        else None
    )
    review_counts = ReviewCounts(
        abandoned=abandoned,
        executed=executed,
        executed_link_inactive=executed_link_inactive,
        executed_pending_link=executed_pending_link,
        unreviewed=unreviewed,
        late_reviewed=late_reviewed,
        executed_during_cooldown=executed_during_cooldown,
        reviewed_total=reviewed_total,
        ratios=ratios,
    )

    related_trades: list[TradeRef] = []
    related_trades_note: str | None = None
    if market in ("HK", "OTHER"):
        related_trades_note = "尚未入账"
    else:
        candidates = list_trade_candidates(
            db,
            user=user,
            symbol=normalized_symbol,
            market=market,
            limit=10,
        )
        related_trades = [TradeRef(**item.model_dump()) for item in candidates]

    improvements = list_improvements(db, user_id=user.id)
    price_outcomes = _compute_mirror_price_outcomes(
        db,
        user=user,
        abandoned_pairs=abandoned_pairs,
        user_tz_name=read_user_timezone(user),
    )

    return MirrorOut(
        symbol=normalized_symbol,
        market=market,
        generated_at=current_time,
        past_impulses=matching_summaries[:20],
        review_counts=review_counts,
        related_trades=related_trades,
        related_trades_note=related_trades_note,
        active_improvement=improvements.active,
        price_outcomes=price_outcomes,
        min_sample_for_ratio=MIN_SAMPLE_FOR_RATIO,
    )


def _serialize_weekly_check_detail(
    head: WeeklyCheck,
    versions: list[WeeklyCheckVersion],
    improvement_public_id_by_id: dict[int, str],
) -> WeeklyCheckDetail:
    version_outs = [
        WeeklyCheckVersionOut(
            public_id=ver.public_id,
            version_no=ver.version_no,
            change_kind=ver.change_kind,
            reason=ver.reason,
            status=ver.status,
            completion_mode=ver.completion_mode,
            went_well=ver.went_well,
            recurring_issue=ver.recurring_issue,
            improvement_public_id=(
                improvement_public_id_by_id.get(ver.improvement_id)
                if ver.improvement_id is not None
                else None
            ),
            summary_snapshot=ver.summary_snapshot or {},
            recorded_at=utc(ver.created_at),
        )
        for ver in versions
    ]
    return WeeklyCheckDetail(
        public_id=head.public_id,
        week=WeekBoundsOut(
            week_start=head.week_start,
            timezone=head.timezone,
            starts_at=utc(head.starts_at),
            ends_at=utc(head.ends_at),
        ),
        recorded_at=utc(head.created_at),
        current=version_outs[-1],
        versions=version_outs,
    )


def get_weekly_check_detail(
    db: Session,
    *,
    user_id: int,
    weekly_check_public_id: str,
) -> WeeklyCheckDetail | None:
    head = (
        db.query(WeeklyCheck)
        .filter(
            WeeklyCheck.user_id == user_id,
            WeeklyCheck.public_id == weekly_check_public_id,
        )
        .first()
    )
    if head is None:
        return None
    versions = (
        db.query(WeeklyCheckVersion)
        .filter(
            WeeklyCheckVersion.user_id == user_id,
            WeeklyCheckVersion.weekly_check_id == head.id,
        )
        .order_by(WeeklyCheckVersion.version_no.asc())
        .all()
    )
    if not versions:
        return None
    imp_ids = sorted({ver.improvement_id for ver in versions if ver.improvement_id is not None})
    imp_public_ids = (
        {
            item_id: pub_id
            for item_id, pub_id in db.query(ImprovementItem.id, ImprovementItem.public_id)
            .filter(
                ImprovementItem.user_id == user_id,
                ImprovementItem.id.in_(imp_ids),
            )
            .all()
        }
        if imp_ids
        else {}
    )
    return _serialize_weekly_check_detail(head, versions, imp_public_ids)


def build_weekly_summary_snapshot_and_model(
    db: Session,
    *,
    user: User,
    week: WeekBoundsOut,
    check: WeeklyCheckDetail | None,
    now: datetime,
) -> tuple[WeeklyCurrentOut, dict]:
    current_time = utc(now)
    starts_at = utc(week.starts_at)
    ends_at = utc(week.ends_at)
    week_end_date = week.week_start + timedelta(days=6)

    trade_rows = (
        active_trade_events_query(db, user_id=user.id)
        .filter(
            PositionEvent.event_time >= starts_at,
            PositionEvent.event_time < ends_at,
        )
        .order_by(PositionEvent.event_time.desc(), PositionEvent.id.desc())
        .all()
    )
    trades: list[WeeklyTradeItemOut] = []
    pending_reasons: list[WeeklyTradeItemOut] = []
    for event, position, account, instrument, asset in trade_rows:
        missing_reason = (
            not (event.reason or "").strip()
            and not (event.invalidation_rule or "").strip()
            and not (event.planned_exit_rule or "").strip()
        )
        item = WeeklyTradeItemOut(
            position_event_public_id=event.public_id,
            trading_position_public_id=position.public_id,
            account_public_id=account.public_id,
            account_name=account.name,
            symbol=_asset_display_symbol(asset, instrument),
            event_type=_enum_str(event.event_type),
            event_time=utc(event.event_time),
            missing_reason=missing_reason,
        )
        trades.append(item)
        if missing_reason:
            pending_reasons.append(item)

    heads, versions_by_impulse, links_by_version = _load_owned_impulses_bundle(
        db,
        user_id=user.id,
    )
    impulses_due: list[ImpulseSummary] = []
    impulses_overdue: list[ImpulseSummary] = []
    this_week_by_state: dict[str, int] = {}
    this_week_total = 0
    pending_link_count = 0

    for head in heads:
        versions = versions_by_impulse.get(head.id)
        if not versions:
            continue
        summary = _build_impulse_summary(head, versions, links_by_version, now=current_time)
        if summary.status == "OPEN" and summary.cooldown_until <= current_time:
            impulses_due.append(summary)
            if summary.cooldown_until < starts_at:
                impulses_overdue.append(summary)
        if starts_at <= summary.occurred_at < ends_at and summary.status != "WITHDRAWN":
            this_week_total += 1
            this_week_by_state[summary.display_state] = (
                this_week_by_state.get(summary.display_state, 0) + 1
            )
        if summary.status == "EXECUTED_PENDING_LINK":
            pending_link_count += 1

    finhub_rows = (
        db.query(ResearchExecutionCheck)
        .filter(
            ResearchExecutionCheck.user_id == user.id,
            ResearchExecutionCheck.checked_at >= starts_at,
            ResearchExecutionCheck.checked_at < ends_at,
        )
        .order_by(ResearchExecutionCheck.checked_at.desc(), ResearchExecutionCheck.id.desc())
        .all()
    )
    finhub_checks = [
        WeeklyFinhubCheckOut(
            public_id=row.public_id,
            brief_id=row.brief_id,
            brief_date=row.brief_date,
            subject_label=row.subject_label,
            execution_status=row.execution_status,
            next_improvement=row.next_improvement,
            checked_at=utc(row.checked_at),
        )
        for row in finhub_rows
    ]
    finhub_next_improvements = [
        row.next_improvement.strip()
        for row in finhub_rows
        if (row.next_improvement or "").strip()
    ]

    journal_rows = (
        db.query(JournalEntry)
        .filter(
            JournalEntry.user_id == user.id,
            JournalEntry.date >= week.week_start,
            JournalEntry.date <= week_end_date,
        )
        .order_by(JournalEntry.date.desc(), JournalEntry.id.desc())
        .all()
    )
    journal_entries = [
        WeeklyJournalEntryOut(
            id=row.id,
            date=row.date,
            excerpt=(row.content or "")[:80],
        )
        for row in journal_rows
    ]

    open_pos_rows = (
        db.query(TradingPosition, TradingAccount, TradeInstrument, AssetMaster)
        .join(TradingAccount, TradingPosition.account_id == TradingAccount.id)
        .join(TradeInstrument, TradingPosition.instrument_id == TradeInstrument.id)
        .join(AssetMaster, TradeInstrument.asset_id == AssetMaster.id)
        .filter(
            TradingPosition.user_id == user.id,
            TradingAccount.user_id == user.id,
            TradingPosition.status == TradingPositionStatus.OPEN,
            TradingPosition.financially_open.is_(True),
            TradingPosition.deleted_at.is_(None),
        )
        .order_by(TradingPosition.opened_at.desc(), TradingPosition.id.desc())
        .all()
    )
    open_positions = [
        WeeklyOpenPositionOut(
            public_id=pos.public_id,
            account_public_id=acct.public_id,
            account_name=acct.name,
            symbol=_asset_display_symbol(asset, instrument),
            side=_enum_str(pos.side),
            opened_at=utc(pos.opened_at),
            base_currency=pos.base_currency,
        )
        for pos, acct, instrument, asset in open_pos_rows
    ]

    latest_snapshots = get_account_valuation_overview(
        db,
        user_id=user.id,
        now=current_time,
    )
    improvements = list_improvements(db, user_id=user.id)

    blocking_reasons: list[str] = []
    if len(trades) > 0:
        blocking_reasons.append("TRADES_PRESENT")
    if this_week_total > 0:
        blocking_reasons.append("IMPULSES_CREATED_THIS_WEEK")
    if len(impulses_due) > 0:
        blocking_reasons.append("IMPULSES_AWAITING_REVIEW")

    quick_eligible = WeeklyQuickEligibilityOut(
        eligible=len(blocking_reasons) == 0,
        blocking_reasons=blocking_reasons,
    )
    impulses_this_week = WeeklyImpulsesSummaryOut(
        total=this_week_total,
        by_state=dict(sorted(this_week_by_state.items())),
    )
    unbooked = WeeklyUnbookedOut(
        pending_link_count=pending_link_count,
        note=UNBOOKED_FIXED_NOTE,
    )

    model = WeeklyCurrentOut(
        generated_at=current_time,
        week=week,
        check=check,
        trades=trades,
        pending_reasons=pending_reasons,
        impulses_due=impulses_due,
        impulses_overdue=impulses_overdue,
        impulses_this_week=impulses_this_week,
        finhub_checks=finhub_checks,
        finhub_next_improvements=finhub_next_improvements,
        journal_entries_count=len(journal_entries),
        journal_entries=journal_entries,
        open_positions=open_positions,
        latest_snapshots=latest_snapshots,
        unbooked=unbooked,
        active_improvement=improvements.active,
        quick_eligible=quick_eligible,
    )
    snapshot = {
        "generated_at": current_time.isoformat(),
        "week_start": week.week_start.isoformat(),
        "timezone": week.timezone,
        "starts_at": starts_at.isoformat(),
        "ends_at": ends_at.isoformat(),
        "trade_count": len(trades),
        "trade_event_public_ids": [item.position_event_public_id for item in trades],
        "pending_reason_count": len(pending_reasons),
        "impulses_due_count": len(impulses_due),
        "impulses_overdue_count": len(impulses_overdue),
        "impulses_this_week_total": this_week_total,
        "impulses_this_week_by_state": dict(sorted(this_week_by_state.items())),
        "finhub_check_count": len(finhub_checks),
        "finhub_check_public_ids": [item.public_id for item in finhub_checks],
        "journal_entry_count": len(journal_entries),
        "open_position_count": len(open_positions),
        "open_position_public_ids": [item.public_id for item in open_positions],
        "snapshot_account_count": len(latest_snapshots.accounts),
        "snapshot_missing_account_count": latest_snapshots.missing_account_count,
        "snapshot_stale_account_count": latest_snapshots.stale_account_count,
        "unbooked_pending_link_count": pending_link_count,
        "active_improvement_public_id": (
            improvements.active.public_id if improvements.active is not None else None
        ),
        "quick_eligible": quick_eligible.eligible,
    }
    return model, snapshot


def get_weekly_current(
    db: Session,
    *,
    user: User,
    now: datetime | None = None,
) -> WeeklyCurrentOut:
    current_time = utc(now) if now is not None else utc_now()
    tz_name = read_user_timezone(user)
    current_week = compute_week_window(current_time, tz_name)
    head = (
        db.query(WeeklyCheck)
        .filter(
            WeeklyCheck.user_id == user.id,
            WeeklyCheck.week_start == current_week.week_start,
        )
        .first()
    )
    check = (
        get_weekly_check_detail(db, user_id=user.id, weekly_check_public_id=head.public_id)
        if head is not None
        else None
    )
    week_bounds = check.week if check is not None else current_week
    model, _snapshot = build_weekly_summary_snapshot_and_model(
        db,
        user=user,
        week=week_bounds,
        check=check,
        now=current_time,
    )
    return model


def list_weekly_history(
    db: Session,
    *,
    user: User,
    limit: int = 12,
    now: datetime | None = None,
) -> list[WeeklyHistoryItemOut]:
    current_time = utc(now) if now is not None else utc_now()
    tz_name = read_user_timezone(user)
    current_week = compute_week_window(current_time, tz_name)
    week_starts = [
        current_week.week_start - timedelta(days=7 * offset)
        for offset in range(limit)
    ]
    heads = (
        db.query(WeeklyCheck)
        .filter(
            WeeklyCheck.user_id == user.id,
            WeeklyCheck.week_start.in_(week_starts),
        )
        .all()
    )
    head_by_start = {head.week_start: head for head in heads}
    head_ids = [head.id for head in heads]
    versions_by_check: dict[int, list[WeeklyCheckVersion]] = defaultdict(list)
    imp_ids: set[int] = set()
    if head_ids:
        for ver in (
            db.query(WeeklyCheckVersion)
            .filter(
                WeeklyCheckVersion.user_id == user.id,
                WeeklyCheckVersion.weekly_check_id.in_(head_ids),
            )
            .order_by(
                WeeklyCheckVersion.weekly_check_id.asc(),
                WeeklyCheckVersion.version_no.asc(),
            )
            .all()
        ):
            versions_by_check[ver.weekly_check_id].append(ver)
            if ver.improvement_id is not None:
                imp_ids.add(ver.improvement_id)

    imp_public_ids = (
        {
            item_id: pub_id
            for item_id, pub_id in db.query(ImprovementItem.id, ImprovementItem.public_id)
            .filter(
                ImprovementItem.user_id == user.id,
                ImprovementItem.id.in_(sorted(imp_ids)),
            )
            .all()
        }
        if imp_ids
        else {}
    )

    items: list[WeeklyHistoryItemOut] = []
    for ws in week_starts:
        head = head_by_start.get(ws)
        if head is not None and versions_by_check.get(head.id):
            detail = _serialize_weekly_check_detail(
                head,
                versions_by_check[head.id],
                imp_public_ids,
            )
            items.append(WeeklyHistoryItemOut(week=detail.week, check=detail, missing=False))
        else:
            items.append(
                WeeklyHistoryItemOut(
                    week=week_window_for_date(ws, tz_name),
                    check=None,
                    missing=True,
                )
            )
    return items


def get_decision_export(
    db: Session,
    *,
    user: User,
    now: datetime | None = None,
) -> DecisionExport:
    current_time = utc(now) if now is not None else utc_now()
    tz_name = read_user_timezone(user)

    heads, versions_by_impulse, links_by_version = _load_owned_impulses_bundle(
        db,
        user_id=user.id,
    )
    heads_asc = sorted(heads, key=lambda row: row.id)
    impulse_public_id_by_id = {head.id: head.public_id for head in heads_asc}

    impulses_out: list[DecisionImpulseExportOut] = []
    total_impulse_versions = 0
    total_trade_links = 0
    for head in heads_asc:
        vers = versions_by_impulse.get(head.id, [])
        version_outs = []
        for ver in vers:
            v_links = links_by_version.get(ver.id, [])
            total_trade_links += len(v_links)
            version_outs.append(_serialize_impulse_version(ver, v_links))
        total_impulse_versions += len(version_outs)
        impulses_out.append(
            DecisionImpulseExportOut(
                public_id=head.public_id,
                entry_mode=head.entry_mode,
                backfill_reason=head.backfill_reason,
                occurred_at=utc(head.occurred_at),
                recorded_at=utc(head.created_at),
                contrarian_answer=head.contrarian_answer,
                versions=version_outs,
            )
        )

    eval_rows = (
        db.query(DecisionPriceEvaluation)
        .filter(DecisionPriceEvaluation.user_id == user.id)
        .order_by(DecisionPriceEvaluation.id.asc())
        .all()
    )
    eval_public_id_by_id = {row.id: row.public_id for row in eval_rows}
    price_evaluations_out = [
        PriceEvaluationOut(
            public_id=row.public_id,
            impulse_public_id=impulse_public_id_by_id[row.impulse_id],
            kind=row.kind,
            result=row.result,
            reason_code=row.reason_code,
            algorithm=row.algorithm,
            impulse_version_no=row.impulse_version_no,
            evaluation_snapshot=row.evaluation_snapshot or {},
            evaluated_at=utc(row.created_at),
        )
        for row in eval_rows
        if row.impulse_id in impulse_public_id_by_id
    ]

    manual_rows = (
        db.query(DecisionManualPrice)
        .filter(DecisionManualPrice.user_id == user.id)
        .order_by(DecisionManualPrice.id.asc())
        .all()
    )
    manual_rows_owned = [
        row for row in manual_rows if row.impulse_id in impulse_public_id_by_id
    ]
    manual_prices_out = _serialize_manual_prices(
        manual_rows_owned,
        impulse_public_id_by_id=impulse_public_id_by_id,
        evaluation_public_id_by_id=eval_public_id_by_id,
    )

    improvements_listed = list_improvements(db, user_id=user.id)
    improvements_out = list(reversed(improvements_listed.history))
    total_improvement_versions = sum(len(item.versions) for item in improvements_out)

    weekly_heads = (
        db.query(WeeklyCheck)
        .filter(WeeklyCheck.user_id == user.id)
        .order_by(WeeklyCheck.week_start.asc(), WeeklyCheck.id.asc())
        .all()
    )
    weekly_head_ids = [row.id for row in weekly_heads]
    weekly_versions_by_check: dict[int, list[WeeklyCheckVersion]] = defaultdict(list)
    imp_ids_needed: set[int] = set()
    if weekly_head_ids:
        for ver in (
            db.query(WeeklyCheckVersion)
            .filter(
                WeeklyCheckVersion.user_id == user.id,
                WeeklyCheckVersion.weekly_check_id.in_(weekly_head_ids),
            )
            .order_by(
                WeeklyCheckVersion.weekly_check_id.asc(),
                WeeklyCheckVersion.version_no.asc(),
            )
            .all()
        ):
            weekly_versions_by_check[ver.weekly_check_id].append(ver)
            if ver.improvement_id is not None:
                imp_ids_needed.add(ver.improvement_id)

    imp_public_ids = (
        {
            item_id: pub_id
            for item_id, pub_id in db.query(ImprovementItem.id, ImprovementItem.public_id)
            .filter(
                ImprovementItem.user_id == user.id,
                ImprovementItem.id.in_(sorted(imp_ids_needed)),
            )
            .all()
        }
        if imp_ids_needed
        else {}
    )
    weekly_checks_out: list[WeeklyCheckDetail] = []
    total_weekly_versions = 0
    for head in weekly_heads:
        vers = weekly_versions_by_check.get(head.id, [])
        if not vers:
            continue
        total_weekly_versions += len(vers)
        weekly_checks_out.append(_serialize_weekly_check_detail(head, vers, imp_public_ids))

    counts = DecisionExportCounts(
        impulses=len(impulses_out),
        impulse_versions=total_impulse_versions,
        trade_links=total_trade_links,
        manual_prices=len(manual_prices_out),
        price_evaluations=len(price_evaluations_out),
        weekly_checks=len(weekly_checks_out),
        weekly_check_versions=total_weekly_versions,
        improvements=len(improvements_out),
        improvement_versions=total_improvement_versions,
    )

    hash_payload = {
        "format": "decision-journal.v1",
        "timezone": tz_name,
        "impulses": [item.model_dump(mode="json") for item in impulses_out],
        "manual_prices": [item.model_dump(mode="json") for item in manual_prices_out],
        "price_evaluations": [item.model_dump(mode="json") for item in price_evaluations_out],
        "weekly_checks": [item.model_dump(mode="json") for item in weekly_checks_out],
        "improvements": [item.model_dump(mode="json") for item in improvements_out],
        "counts": counts.model_dump(mode="json"),
    }
    checksum = hashlib.sha256(
        json.dumps(
            hash_payload,
            sort_keys=True,
            ensure_ascii=False,
            separators=(",", ":"),
        ).encode("utf-8")
    ).hexdigest()

    return DecisionExport(
        format="decision-journal.v1",
        exported_at=current_time,
        timezone=tz_name,
        impulses=impulses_out,
        manual_prices=manual_prices_out,
        price_evaluations=price_evaluations_out,
        weekly_checks=weekly_checks_out,
        improvements=improvements_out,
        counts=counts,
        sha256=checksum,
    )
