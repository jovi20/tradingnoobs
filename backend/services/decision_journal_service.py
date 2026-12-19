"""Append-only command service for PJ-006 slice 1 decision journal.

Never writes TradingPosition, PositionEvent, AccountLedgerEntry,
AccountValuationSnapshot, ResearchExecutionCheck, or JournalEntry.
"""
from __future__ import annotations

from datetime import datetime, timedelta, timezone
import uuid
from zoneinfo import ZoneInfo

from fastapi import HTTPException
from sqlalchemy import text
from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import Session

from decision_schemas import (
    ArchiveOverdue,
    ArchiveOverdueOut,
    ImpulseCreate,
    ImpulseReview,
    ImpulseRevision,
    ImprovementChoice,
    ImprovementRevision,
    ManualPriceCreate,
    ManualPriceOut,
    ManualPriceRevision,
    ManualPriceWithdraw,
    WeekBoundsOut,
    WeeklyCheckCreate,
    WeeklyCheckRestore,
    WeeklyCheckRevision,
    Withdraw,
)
from models import (
    DecisionImpulse,
    DecisionImpulseTradeLink,
    DecisionImpulseVersion,
    DecisionManualPrice,
    DecisionPriceEvaluation,
    ImprovementItem,
    ImprovementItemVersion,
    PositionEvent,
    TradingAccount,
    TradingPosition,
    TradingPositionStatus,
    User,
    WeeklyCheck,
    WeeklyCheckVersion,
)
from services.capability_service import is_effective_capability_enabled
from services.decision_read_service import (
    DECISION_PRICE_EVIDENCE_CAPABILITY,
    build_weekly_summary_snapshot_and_model,
    compute_week_window,
    get_improvement_detail,
    get_impulse_detail,
    get_weekly_check_detail,
    utc,
    utc_now,
)
from services.financial_command_service import (
    FinancialCommandError,
    begin_financial_command,
    complete_financial_command,
    financial_request_id,
)
from services.timezone_service import (
    LocalDateTimeError,
    normalize_iana_timezone,
    normalize_user_datetime_to_utc,
)
from services.trading_position_write_service import (
    TRADE_EVENT_TYPES,
    _active_trade_events,
)

SCOPE_IMPULSE_CREATE = "decision.impulse.create.v1"
SCOPE_IMPULSE_REVISE = "decision.impulse.revise.v1"
SCOPE_IMPULSE_REVIEW = "decision.impulse.review.v1"
SCOPE_IMPULSE_WITHDRAW = "decision.impulse.withdraw.v1"
SCOPE_IMPULSE_ARCHIVE_OVERDUE = "decision.impulse.archive-overdue.v1"
SCOPE_MANUAL_PRICE_CREATE = "decision.manual-price.create.v1"
SCOPE_MANUAL_PRICE_REVISE = "decision.manual-price.revise.v1"
SCOPE_MANUAL_PRICE_WITHDRAW = "decision.manual-price.withdraw.v1"
SCOPE_WEEKLY_CREATE = "decision.weekly-check.create.v1"
SCOPE_WEEKLY_REVISE = "decision.weekly-check.revise.v1"
SCOPE_WEEKLY_WITHDRAW = "decision.weekly-check.withdraw.v1"
SCOPE_WEEKLY_RESTORE = "decision.weekly-check.restore.v1"
SCOPE_IMPROVEMENT_REVISE = "decision.improvement.revise.v1"
SCOPE_IMPROVEMENT_WITHDRAW = "decision.improvement.withdraw.v1"

ARCHIVE_OVERDUE_REASON = "断更归档：周检时冷静期已过，未复核"
SUPERSEDE_DEFAULT_REASON = "周检替换为新改进项"
MAX_COOLDOWN_HOURS = 720
MAX_BACKFILL_DAYS = 30
LINK_TIME_TOLERANCE = timedelta(minutes=5)


def fail(code: str, message: str, status_code: int = 409, **extra):
    detail = {"code": code, "message": message}
    if extra:
        detail.update(extra)
    raise HTTPException(status_code=status_code, detail=detail)


def _require_user_timezone(user: User) -> str:
    try:
        return normalize_iana_timezone(user.timezone)
    except ValueError:
        fail(
            "TIMEZONE_REQUIRED",
            "Select a valid IANA timezone before writing journal data",
            428,
        )


def _current_time(now: datetime | None) -> datetime:
    return utc(now) if now is not None else utc_now()


def lock_decision_owner(db: Session, *, user_id: int) -> User | None:
    """Serialize all decision journal writes for a single user."""
    user = (
        db.query(User)
        .filter(User.id == user_id)
        .with_for_update()
        .first()
    )
    if user is not None and db.get_bind().dialect.name == "sqlite":
        db.execute(
            text(
                """
                UPDATE users
                SET status = status
                WHERE id = :user_id
                """
            ),
            {"user_id": user.id},
        )
    return user


def _owned_impulse(db: Session, *, user_id: int, impulse_public_id: str) -> DecisionImpulse:
    row = (
        db.query(DecisionImpulse)
        .filter(
            DecisionImpulse.user_id == user_id,
            DecisionImpulse.public_id == impulse_public_id,
        )
        .first()
    )
    if row is None:
        fail("DECISION_NOT_FOUND", "冲动记录不存在", 404)
    return row


def _owned_manual_price(
    db: Session,
    *,
    user_id: int,
    manual_price_public_id: str,
) -> tuple[DecisionManualPrice, DecisionImpulse]:
    row = (
        db.query(DecisionManualPrice, DecisionImpulse)
        .join(
            DecisionImpulse,
            (DecisionManualPrice.impulse_id == DecisionImpulse.id)
            & (DecisionImpulse.user_id == user_id),
        )
        .filter(
            DecisionManualPrice.user_id == user_id,
            DecisionManualPrice.public_id == manual_price_public_id,
        )
        .first()
    )
    if row is None:
        fail("DECISION_NOT_FOUND", "手动价格记录不存在", 404)
    return row[0], row[1]


def _owned_weekly_check(
    db: Session,
    *,
    user_id: int,
    weekly_check_public_id: str,
) -> WeeklyCheck:
    row = (
        db.query(WeeklyCheck)
        .filter(
            WeeklyCheck.user_id == user_id,
            WeeklyCheck.public_id == weekly_check_public_id,
        )
        .first()
    )
    if row is None:
        fail("DECISION_NOT_FOUND", "周检记录不存在", 404)
    return row


def _owned_improvement(
    db: Session,
    *,
    user_id: int,
    improvement_public_id: str,
) -> ImprovementItem:
    row = (
        db.query(ImprovementItem)
        .join(
            WeeklyCheck,
            (ImprovementItem.origin_weekly_check_id == WeeklyCheck.id)
            & (WeeklyCheck.user_id == user_id),
        )
        .filter(
            ImprovementItem.user_id == user_id,
            ImprovementItem.public_id == improvement_public_id,
        )
        .first()
    )
    if row is None:
        fail("DECISION_NOT_FOUND", "改进项不存在", 404)
    return row


def resolve_owned_trade_event(
    db: Session,
    *,
    user_id: int,
    position_event_public_id: str,
) -> tuple[PositionEvent, TradingPosition, TradingAccount]:
    """Verify full event -> position -> account owner chain before any writes."""
    event = (
        db.query(PositionEvent)
        .filter(
            PositionEvent.public_id == position_event_public_id,
            PositionEvent.user_id == user_id,
        )
        .first()
    )
    if event is None:
        fail("DECISION_LINK_TARGET_NOT_FOUND", "关联成交不存在", 404)

    position = (
        db.query(TradingPosition)
        .filter(
            TradingPosition.id == event.position_id,
            TradingPosition.user_id == user_id,
            TradingPosition.account_id == event.account_id,
            TradingPosition.instrument_id == event.instrument_id,
        )
        .first()
    )
    if position is None:
        fail("DECISION_LINK_TARGET_NOT_FOUND", "关联成交不存在", 404)

    account = (
        db.query(TradingAccount)
        .filter(
            TradingAccount.id == event.account_id,
            TradingAccount.user_id == user_id,
        )
        .first()
    )
    if account is None:
        fail("DECISION_LINK_TARGET_NOT_FOUND", "关联成交不存在", 404)

    return event, position, account


def _validate_new_trade_event(
    db: Session,
    *,
    impulse: DecisionImpulse,
    event: PositionEvent,
    position: TradingPosition,
) -> None:
    if event.event_type not in TRADE_EVENT_TYPES:
        fail(
            "DECISION_VALIDATION_FAILED",
            "只能关联 OPEN/ADD/REDUCE/CLOSE 成交事件",
            422,
        )
    if position.status == TradingPositionStatus.VOID or position.deleted_at is not None:
        fail("DECISION_LINK_TARGET_INACTIVE", "关联成交所在持仓已作废", 409)
    active_ids = {row.id for row in _active_trade_events(db, position)}
    if event.id not in active_ids:
        fail("DECISION_LINK_TARGET_INACTIVE", "关联成交已被撤销", 409)
    if utc(event.event_time) < utc(impulse.occurred_at) - LINK_TIME_TOLERANCE:
        fail(
            "DECISION_VALIDATION_FAILED",
            "关联成交时间早于冲动发生时间",
            422,
        )


def _latest_impulse_version(
    db: Session,
    *,
    user_id: int,
    impulse_id: int,
) -> DecisionImpulseVersion:
    row = (
        db.query(DecisionImpulseVersion)
        .filter(
            DecisionImpulseVersion.user_id == user_id,
            DecisionImpulseVersion.impulse_id == impulse_id,
        )
        .order_by(DecisionImpulseVersion.version_no.desc())
        .first()
    )
    if row is None:
        fail("DECISION_NOT_FOUND", "冲动版本不存在", 404)
    return row


def _latest_weekly_check_version(
    db: Session,
    *,
    user_id: int,
    weekly_check_id: int,
) -> WeeklyCheckVersion:
    row = (
        db.query(WeeklyCheckVersion)
        .filter(
            WeeklyCheckVersion.user_id == user_id,
            WeeklyCheckVersion.weekly_check_id == weekly_check_id,
        )
        .order_by(WeeklyCheckVersion.version_no.desc())
        .first()
    )
    if row is None:
        fail("DECISION_NOT_FOUND", "周检版本不存在", 404)
    return row


def _latest_improvement_version(
    db: Session,
    *,
    user_id: int,
    improvement_item_id: int,
) -> ImprovementItemVersion:
    row = (
        db.query(ImprovementItemVersion)
        .filter(
            ImprovementItemVersion.user_id == user_id,
            ImprovementItemVersion.improvement_item_id == improvement_item_id,
        )
        .order_by(ImprovementItemVersion.version_no.desc())
        .first()
    )
    if row is None:
        fail("DECISION_NOT_FOUND", "改进项版本不存在", 404)
    return row


def _find_active_improvement(
    db: Session,
    *,
    user_id: int,
) -> tuple[ImprovementItem, ImprovementItemVersion] | None:
    items = (
        db.query(ImprovementItem)
        .filter(ImprovementItem.user_id == user_id)
        .order_by(ImprovementItem.id.desc())
        .all()
    )
    for item in items:
        latest = _latest_improvement_version(
            db,
            user_id=user_id,
            improvement_item_id=item.id,
        )
        if latest.status == "ACTIVE":
            return item, latest
    return None


def _copy_links_to_version(
    db: Session,
    *,
    user_id: int,
    source_version_id: int,
    target_version_id: int,
) -> None:
    existing_links = (
        db.query(DecisionImpulseTradeLink)
        .filter(
            DecisionImpulseTradeLink.user_id == user_id,
            DecisionImpulseTradeLink.impulse_version_id == source_version_id,
        )
        .order_by(DecisionImpulseTradeLink.id.asc())
        .all()
    )
    for link in existing_links:
        db.add(
            DecisionImpulseTradeLink(
                impulse_version_id=target_version_id,
                user_id=user_id,
                position_event_public_id=link.position_event_public_id,
                trading_position_public_id=link.trading_position_public_id,
                account_public_id=link.account_public_id,
                event_type_at_link=link.event_type_at_link,
                event_time_at_link=utc(link.event_time_at_link),
            )
        )


def _handle_integrity_error(exc: IntegrityError) -> None:
    message = str(getattr(exc, "orig", exc)).lower()
    if "uq_weekly_checks_user_week" in message or (
        "weekly_checks.user_id" in message and "weekly_checks.week_start" in message
    ):
        fail("WEEKLY_CHECK_EXISTS", "本周已有周检，请改用修订", 409)
    fail("DECISION_VERSION_CONFLICT", "记录版本已变化，请刷新后重试", 409)


def _serialize_manual_price_row(
    db: Session,
    *,
    user_id: int,
    impulse: DecisionImpulse,
    row: DecisionManualPrice,
) -> ManualPriceOut:
    rows = (
        db.query(DecisionManualPrice)
        .filter(
            DecisionManualPrice.user_id == user_id,
            DecisionManualPrice.impulse_id == impulse.id,
        )
        .order_by(DecisionManualPrice.id.asc())
        .all()
    )
    by_id = {item.id: item for item in rows}
    parent = by_id.get(row.revision_of_id) if row.revision_of_id is not None else None
    child = next((item for item in rows if item.revision_of_id == row.id), None)
    eval_public_id = None
    if row.evaluation_id is not None:
        eval_row = (
            db.query(DecisionPriceEvaluation.public_id)
            .filter(
                DecisionPriceEvaluation.user_id == user_id,
                DecisionPriceEvaluation.id == row.evaluation_id,
            )
            .first()
        )
        if eval_row is not None:
            eval_public_id = eval_row[0]
    return ManualPriceOut(
        public_id=row.public_id,
        impulse_public_id=impulse.public_id,
        kind=row.kind,
        observed_date=row.observed_date,
        price=row.price,
        currency=row.currency,
        touch_result=row.touch_result,
        evaluation_public_id=eval_public_id,
        source_note=row.source_note,
        revision_of=parent.public_id if parent is not None else None,
        superseded_by=child.public_id if child is not None else None,
        reason=row.reason,
        withdrawn=bool(row.withdrawn),
        recorded_at=utc(row.created_at),
    )


def _resolve_latest_better_price_evaluation_id(
    db: Session,
    *,
    user: User,
    impulse_id: int,
) -> int | None:
    if not is_effective_capability_enabled(
        db,
        DECISION_PRICE_EVIDENCE_CAPABILITY,
        actor_key=user.public_id,
    ):
        return None
    row = (
        db.query(DecisionPriceEvaluation.id)
        .filter(
            DecisionPriceEvaluation.user_id == user.id,
            DecisionPriceEvaluation.impulse_id == impulse_id,
            DecisionPriceEvaluation.kind == "BETTER_PRICE",
        )
        .order_by(DecisionPriceEvaluation.id.desc())
        .first()
    )
    return int(row[0]) if row is not None else None


def _validate_manual_price_fields(
    data: ManualPriceCreate,
    *,
    tz_name: str,
    now: datetime,
) -> None:
    local_today = utc(now).astimezone(ZoneInfo(tz_name)).date()
    if data.observed_date > local_today:
        fail(
            "DECISION_VALIDATION_FAILED",
            "观测交易日不能晚于当前日期",
            422,
        )
    if data.kind == "PRICE_OBSERVATION":
        if data.price is None or data.touch_result is not None:
            fail(
                "DECISION_VALIDATION_FAILED",
                "PRICE_OBSERVATION 必须提供 price 且不能提供 touch_result",
                422,
            )
    elif data.kind == "TOUCH_CONFIRMATION":
        if data.touch_result is None:
            fail(
                "DECISION_VALIDATION_FAILED",
                "TOUCH_CONFIRMATION 必须提供 touch_result",
                422,
            )


def _validate_improvement_choice(
    choice: ImprovementChoice,
    *,
    active_pair: tuple[ImprovementItem, ImprovementItemVersion] | None,
) -> None:
    active_public_id = active_pair[0].public_id if active_pair is not None else None
    if choice.action == "KEEP":
        if choice.text is not None:
            fail(
                "DECISION_VALIDATION_FAILED",
                "KEEP 操作不能提交新的改进项文字",
                422,
            )
        if active_pair is None:
            fail("IMPROVEMENT_ACTIVE_CONFLICT", "当前没有可保留的活跃改进项", 409)
        if (
            choice.expected_active_public_id is not None
            and choice.expected_active_public_id != active_public_id
        ):
            fail("IMPROVEMENT_ACTIVE_CONFLICT", "当前活跃改进项已变化，请刷新后重试", 409)
    elif choice.action == "NONE":
        if choice.text is not None:
            fail(
                "DECISION_VALIDATION_FAILED",
                "NONE 操作不能提交改进项文字",
                422,
            )
        if (
            choice.expected_active_public_id is not None
            and choice.expected_active_public_id != active_public_id
        ):
            fail("IMPROVEMENT_ACTIVE_CONFLICT", "当前活跃改进项已变化，请刷新后重试", 409)
    elif choice.action == "REPLACE":
        if not choice.text or not choice.text.strip():
            fail(
                "DECISION_VALIDATION_FAILED",
                "REPLACE 操作必须填写新的改进项文字",
                422,
            )
        if (
            choice.expected_active_public_id is not None
            and choice.expected_active_public_id != active_public_id
        ):
            fail("IMPROVEMENT_ACTIVE_CONFLICT", "当前活跃改进项已变化，请刷新后重试", 409)


def _apply_improvement_choice(
    db: Session,
    *,
    user_id: int,
    weekly_check_id: int,
    choice: ImprovementChoice,
    active_pair: tuple[ImprovementItem, ImprovementItemVersion] | None,
    request_id: str,
    supersede_reason: str,
) -> tuple[int | None, str | None]:
    if choice.action == "KEEP":
        assert active_pair is not None
        return active_pair[0].id, active_pair[0].public_id
    if choice.action == "NONE":
        if active_pair is not None:
            return active_pair[0].id, active_pair[0].public_id
        return None, None

    assert choice.action == "REPLACE" and choice.text is not None
    new_item = ImprovementItem(
        user_id=user_id,
        origin_weekly_check_id=weekly_check_id,
        request_id=request_id,
    )
    db.add(new_item)
    db.flush()
    db.add(
        ImprovementItemVersion(
            improvement_item_id=new_item.id,
            user_id=user_id,
            version_no=1,
            change_kind="CREATE",
            status="ACTIVE",
            text=choice.text.strip(),
            reason="",
            superseded_by_id=None,
            request_id=request_id,
        )
    )
    if active_pair is not None:
        old_item, old_ver = active_pair
        db.add(
            ImprovementItemVersion(
                improvement_item_id=old_item.id,
                user_id=user_id,
                version_no=old_ver.version_no + 1,
                change_kind="SUPERSEDE",
                status="SUPERSEDED",
                text=old_ver.text,
                reason=supersede_reason.strip() or SUPERSEDE_DEFAULT_REASON,
                superseded_by_id=new_item.id,
                request_id=request_id,
            )
        )
    db.flush()
    return new_item.id, new_item.public_id


# ---------------------------------------------------------------------------
# 1-5: Impulse write commands
# ---------------------------------------------------------------------------


def create_impulse(
    db: Session,
    *,
    user: User,
    data: ImpulseCreate,
    idempotency_key: str | None,
    request_id: str | None,
    now: datetime | None = None,
) -> dict:
    tz_name = _require_user_timezone(user)
    try:
        lock_decision_owner(db, user_id=user.id)
        payload = data.model_dump(mode="json")
        command = begin_financial_command(
            db,
            user_id=user.id,
            scope=SCOPE_IMPULSE_CREATE,
            idempotency_key=idempotency_key,
            request_payload=payload,
        )
        if command.replay_response is not None:
            db.rollback()
            return command.replay_response

        req_id = financial_request_id(request_id, fallback=f"decision-impulse:{uuid.uuid4()}")
        normalized_symbol = data.symbol.strip().upper()
        if not normalized_symbol:
            fail("DECISION_VALIDATION_FAILED", "标的不能为空", 422)

        current_time = _current_time(now)
        if data.backfill is None:
            head = DecisionImpulse(
                user_id=user.id,
                entry_mode="LIVE",
                backfill_reason="",
                contrarian_answer=data.contrarian_answer,
                request_id=req_id,
            )
        else:
            occurred_at_utc = normalize_user_datetime_to_utc(
                data.backfill.occurred_at,
                timezone_name=tz_name,
            )
            if occurred_at_utc >= current_time or occurred_at_utc < current_time - timedelta(
                days=MAX_BACKFILL_DAYS
            ):
                fail(
                    "DECISION_VALIDATION_FAILED",
                    "补记发生时间必须早于当前时间且在 30 天内",
                    422,
                )
            head = DecisionImpulse(
                user_id=user.id,
                entry_mode="BACKFILL",
                occurred_at=occurred_at_utc,
                backfill_reason=data.backfill.reason,
                contrarian_answer=data.contrarian_answer,
                request_id=req_id,
            )

        db.add(head)
        db.flush()
        db.refresh(head)

        occurred_at_db = utc(head.occurred_at)
        cooldown_until = occurred_at_db + timedelta(hours=data.cooldown_hours)
        version = DecisionImpulseVersion(
            impulse_id=head.id,
            user_id=user.id,
            version_no=1,
            change_kind="CREATE",
            reason="",
            symbol=normalized_symbol,
            market=data.market,
            intended_action=data.intended_action,
            trigger_type=data.trigger_type,
            trigger_note=data.trigger_note,
            intent_note=data.intent_note,
            seen_price=data.seen_price.price if data.seen_price is not None else None,
            seen_price_currency=(
                data.seen_price.currency if data.seen_price is not None else None
            ),
            seen_price_source=(
                data.seen_price.source if data.seen_price is not None else ""
            ),
            cooldown_until=cooldown_until,
            status="OPEN",
            review_judgement=None,
            review_note="",
            pending_link_note="",
            request_id=req_id,
        )
        db.add(version)
        db.flush()
        db.refresh(version)

        detail = get_impulse_detail(
            db,
            user_id=user.id,
            impulse_public_id=head.public_id,
            now=current_time,
        )
        assert detail is not None
        response = detail.model_dump(mode="json")
        complete_financial_command(
            db,
            record=command.record,
            response_json=response,
            source_fact_public_id=head.public_id,
        )
        db.commit()
        return response
    except (FinancialCommandError, LocalDateTimeError) as exc:
        db.rollback()
        fail(exc.code, str(exc), getattr(exc, "http_status", 422))
    except IntegrityError as exc:
        db.rollback()
        _handle_integrity_error(exc)
    except HTTPException:
        db.rollback()
        raise


def revise_impulse(
    db: Session,
    *,
    user: User,
    impulse_public_id: str,
    data: ImpulseRevision,
    idempotency_key: str | None,
    request_id: str | None,
    now: datetime | None = None,
) -> dict:
    tz_name = _require_user_timezone(user)
    impulse = _owned_impulse(db, user_id=user.id, impulse_public_id=impulse_public_id)
    try:
        lock_decision_owner(db, user_id=user.id)
        payload = data.model_dump(mode="json") | {"impulse_public_id": impulse.public_id}
        command = begin_financial_command(
            db,
            user_id=user.id,
            scope=SCOPE_IMPULSE_REVISE,
            idempotency_key=idempotency_key,
            request_payload=payload,
        )
        if command.replay_response is not None:
            db.rollback()
            return command.replay_response

        current = _latest_impulse_version(db, user_id=user.id, impulse_id=impulse.id)
        if current.version_no != data.expected_version:
            fail("DECISION_VERSION_CONFLICT", "冲动版本已变化，请刷新后重试", 409)
        if current.status == "WITHDRAWN":
            fail("DECISION_INVALID_TRANSITION", "已撤回的冲动记录不能修订", 409)

        if data.clear_seen_price and data.seen_price is not None:
            fail(
                "DECISION_VALIDATION_FAILED",
                "不能同时清空并设置看到的价格",
                422,
            )

        current_time = _current_time(now)
        new_cooldown = utc(current.cooldown_until)
        if data.cooldown_until is not None:
            if current.status != "OPEN":
                fail(
                    "DECISION_INVALID_TRANSITION",
                    "只有待复核或冷静中的冲动可以修订冷静期",
                    409,
                )
            candidate_cooldown = normalize_user_datetime_to_utc(
                data.cooldown_until,
                timezone_name=tz_name,
            )
            occurred_at_utc = utc(impulse.occurred_at)
            min_allowed = max(occurred_at_utc, current_time)
            max_allowed = occurred_at_utc + timedelta(hours=MAX_COOLDOWN_HOURS)
            if (
                candidate_cooldown < min_allowed
                or candidate_cooldown <= occurred_at_utc
                or candidate_cooldown > max_allowed
            ):
                fail(
                    "DECISION_VALIDATION_FAILED",
                    "新冷静期截止时间不能早于当前时间或发生时间，且不得超过发生后 720 小时",
                    422,
                )
            new_cooldown = candidate_cooldown

        if data.symbol is not None:
            new_symbol = data.symbol.strip().upper()
            if not new_symbol:
                fail("DECISION_VALIDATION_FAILED", "标的不能为空", 422)
        else:
            new_symbol = current.symbol

        if data.clear_seen_price:
            new_seen_price = None
            new_seen_currency = None
            new_seen_source = ""
        elif data.seen_price is not None:
            new_seen_price = data.seen_price.price
            new_seen_currency = data.seen_price.currency
            new_seen_source = data.seen_price.source
        else:
            new_seen_price = current.seen_price
            new_seen_currency = current.seen_price_currency
            new_seen_source = current.seen_price_source

        req_id = financial_request_id(request_id, fallback=f"decision-impulse-revise:{uuid.uuid4()}")
        new_version = DecisionImpulseVersion(
            impulse_id=impulse.id,
            user_id=user.id,
            version_no=current.version_no + 1,
            change_kind="REVISE",
            reason=data.reason,
            symbol=new_symbol,
            market=data.market if data.market is not None else current.market,
            intended_action=(
                data.intended_action
                if data.intended_action is not None
                else current.intended_action
            ),
            trigger_type=(
                data.trigger_type
                if data.trigger_type is not None
                else current.trigger_type
            ),
            trigger_note=(
                data.trigger_note
                if data.trigger_note is not None
                else current.trigger_note
            ),
            intent_note=(
                data.intent_note
                if data.intent_note is not None
                else current.intent_note
            ),
            seen_price=new_seen_price,
            seen_price_currency=new_seen_currency,
            seen_price_source=new_seen_source,
            cooldown_until=new_cooldown,
            status=current.status,
            review_judgement=current.review_judgement,
            review_note=current.review_note,
            pending_link_note=current.pending_link_note,
            request_id=req_id,
        )
        db.add(new_version)
        db.flush()
        _copy_links_to_version(
            db,
            user_id=user.id,
            source_version_id=current.id,
            target_version_id=new_version.id,
        )
        db.flush()

        detail = get_impulse_detail(
            db,
            user_id=user.id,
            impulse_public_id=impulse.public_id,
            now=current_time,
        )
        assert detail is not None
        response = detail.model_dump(mode="json")
        complete_financial_command(
            db,
            record=command.record,
            response_json=response,
            source_fact_public_id=new_version.public_id,
        )
        db.commit()
        return response
    except (FinancialCommandError, LocalDateTimeError) as exc:
        db.rollback()
        fail(exc.code, str(exc), getattr(exc, "http_status", 422))
    except IntegrityError as exc:
        db.rollback()
        _handle_integrity_error(exc)
    except HTTPException:
        db.rollback()
        raise


def review_impulse(
    db: Session,
    *,
    user: User,
    impulse_public_id: str,
    data: ImpulseReview,
    idempotency_key: str | None,
    request_id: str | None,
    now: datetime | None = None,
) -> dict:
    _require_user_timezone(user)
    impulse = _owned_impulse(db, user_id=user.id, impulse_public_id=impulse_public_id)

    # Check trade event ownership chain BEFORE locking or recording idempotency.
    pre_current = _latest_impulse_version(db, user_id=user.id, impulse_id=impulse.id)
    pre_existing_link_ids = {
        row[0]
        for row in db.query(DecisionImpulseTradeLink.position_event_public_id)
        .filter(
            DecisionImpulseTradeLink.user_id == user.id,
            DecisionImpulseTradeLink.impulse_version_id == pre_current.id,
        )
        .all()
    }
    for raw_event_id in data.position_event_public_ids:
        event_id = raw_event_id.strip()
        if not event_id:
            continue
        if event_id not in pre_existing_link_ids:
            resolve_owned_trade_event(
                db,
                user_id=user.id,
                position_event_public_id=event_id,
            )

    try:
        lock_decision_owner(db, user_id=user.id)
        payload = data.model_dump(mode="json") | {"impulse_public_id": impulse.public_id}
        command = begin_financial_command(
            db,
            user_id=user.id,
            scope=SCOPE_IMPULSE_REVIEW,
            idempotency_key=idempotency_key,
            request_payload=payload,
        )
        if command.replay_response is not None:
            db.rollback()
            return command.replay_response

        current = _latest_impulse_version(db, user_id=user.id, impulse_id=impulse.id)
        if current.version_no != data.expected_version:
            fail("DECISION_VERSION_CONFLICT", "冲动版本已变化，请刷新后重试", 409)
        if current.status == "WITHDRAWN":
            fail("DECISION_INVALID_TRANSITION", "已撤回的冲动记录不能复核", 409)

        change_kind = "REVIEW" if current.status == "OPEN" else "REVISE_REVIEW"
        if change_kind == "REVISE_REVIEW" and not data.reason.strip():
            fail("DECISION_VALIDATION_FAILED", "改判复核必须填写原因", 422)

        cleaned_ids = [item.strip() for item in data.position_event_public_ids]
        if any(not item for item in cleaned_ids):
            fail("DECISION_VALIDATION_FAILED", "关联成交 ID 不能为空", 422)
        if len(set(cleaned_ids)) != len(cleaned_ids):
            fail("DECISION_VALIDATION_FAILED", "关联成交 ID 不能重复", 422)

        existing_links_by_event_id = {
            link.position_event_public_id: link
            for link in db.query(DecisionImpulseTradeLink)
            .filter(
                DecisionImpulseTradeLink.user_id == user.id,
                DecisionImpulseTradeLink.impulse_version_id == current.id,
            )
            .all()
        }

        new_link_specs: list[tuple[str, str, str, str, datetime]] = []
        if data.outcome == "EXECUTED":
            if not cleaned_ids:
                fail(
                    "DECISION_VALIDATION_FAILED",
                    "复核为已执行时必须关联至少一笔有效成交",
                    422,
                )
            for event_public_id in cleaned_ids:
                if event_public_id in existing_links_by_event_id:
                    prior = existing_links_by_event_id[event_public_id]
                    new_link_specs.append(
                        (
                            prior.position_event_public_id,
                            prior.trading_position_public_id,
                            prior.account_public_id,
                            prior.event_type_at_link,
                            utc(prior.event_time_at_link),
                        )
                    )
                else:
                    event, position, account = resolve_owned_trade_event(
                        db,
                        user_id=user.id,
                        position_event_public_id=event_public_id,
                    )
                    _validate_new_trade_event(
                        db,
                        impulse=impulse,
                        event=event,
                        position=position,
                    )
                    event_type_str = (
                        event.event_type.value
                        if hasattr(event.event_type, "value")
                        else str(event.event_type)
                    )
                    new_link_specs.append(
                        (
                            event.public_id,
                            position.public_id,
                            account.public_id,
                            event_type_str,
                            utc(event.event_time),
                        )
                    )
        else:
            if cleaned_ids:
                fail(
                    "DECISION_VALIDATION_FAILED",
                    "仅已执行状态允许关联成交",
                    422,
                )
            if data.outcome == "EXECUTED_PENDING_LINK" and not data.pending_link_note.strip():
                fail(
                    "DECISION_VALIDATION_FAILED",
                    "已执行、待关联必须填写说明",
                    422,
                )

        req_id = financial_request_id(request_id, fallback=f"decision-impulse-review:{uuid.uuid4()}")
        new_version = DecisionImpulseVersion(
            impulse_id=impulse.id,
            user_id=user.id,
            version_no=current.version_no + 1,
            change_kind=change_kind,
            reason=data.reason.strip(),
            symbol=current.symbol,
            market=current.market,
            intended_action=current.intended_action,
            trigger_type=current.trigger_type,
            trigger_note=current.trigger_note,
            intent_note=current.intent_note,
            seen_price=current.seen_price,
            seen_price_currency=current.seen_price_currency,
            seen_price_source=current.seen_price_source,
            cooldown_until=utc(current.cooldown_until),
            status=data.outcome,
            review_judgement=data.judgement,
            review_note=data.review_note,
            pending_link_note=(
                data.pending_link_note.strip()
                if data.outcome == "EXECUTED_PENDING_LINK"
                else ""
            ),
            request_id=req_id,
        )
        db.add(new_version)
        db.flush()

        for (
            event_pub_id,
            pos_pub_id,
            acct_pub_id,
            ev_type,
            ev_time,
        ) in new_link_specs:
            db.add(
                DecisionImpulseTradeLink(
                    impulse_version_id=new_version.id,
                    user_id=user.id,
                    position_event_public_id=event_pub_id,
                    trading_position_public_id=pos_pub_id,
                    account_public_id=acct_pub_id,
                    event_type_at_link=ev_type,
                    event_time_at_link=ev_time,
                )
            )
        db.flush()

        current_time = _current_time(now)
        detail = get_impulse_detail(
            db,
            user_id=user.id,
            impulse_public_id=impulse.public_id,
            now=current_time,
        )
        assert detail is not None
        response = detail.model_dump(mode="json")
        complete_financial_command(
            db,
            record=command.record,
            response_json=response,
            source_fact_public_id=new_version.public_id,
        )
        db.commit()
        return response
    except (FinancialCommandError, LocalDateTimeError) as exc:
        db.rollback()
        fail(exc.code, str(exc), getattr(exc, "http_status", 422))
    except IntegrityError as exc:
        db.rollback()
        _handle_integrity_error(exc)
    except HTTPException:
        db.rollback()
        raise


def withdraw_impulse(
    db: Session,
    *,
    user: User,
    impulse_public_id: str,
    data: Withdraw,
    idempotency_key: str | None,
    request_id: str | None,
    now: datetime | None = None,
) -> dict:
    _require_user_timezone(user)
    impulse = _owned_impulse(db, user_id=user.id, impulse_public_id=impulse_public_id)
    try:
        lock_decision_owner(db, user_id=user.id)
        payload = data.model_dump(mode="json") | {"impulse_public_id": impulse.public_id}
        command = begin_financial_command(
            db,
            user_id=user.id,
            scope=SCOPE_IMPULSE_WITHDRAW,
            idempotency_key=idempotency_key,
            request_payload=payload,
        )
        if command.replay_response is not None:
            db.rollback()
            return command.replay_response

        current = _latest_impulse_version(db, user_id=user.id, impulse_id=impulse.id)
        if current.version_no != data.expected_version:
            fail("DECISION_VERSION_CONFLICT", "冲动版本已变化，请刷新后重试", 409)
        if current.status == "WITHDRAWN":
            fail("DECISION_INVALID_TRANSITION", "冲动记录已经撤回", 409)

        req_id = financial_request_id(request_id, fallback=f"decision-impulse-withdraw:{uuid.uuid4()}")
        new_version = DecisionImpulseVersion(
            impulse_id=impulse.id,
            user_id=user.id,
            version_no=current.version_no + 1,
            change_kind="WITHDRAW",
            reason=data.reason,
            symbol=current.symbol,
            market=current.market,
            intended_action=current.intended_action,
            trigger_type=current.trigger_type,
            trigger_note=current.trigger_note,
            intent_note=current.intent_note,
            seen_price=current.seen_price,
            seen_price_currency=current.seen_price_currency,
            seen_price_source=current.seen_price_source,
            cooldown_until=utc(current.cooldown_until),
            status="WITHDRAWN",
            review_judgement=current.review_judgement,
            review_note=current.review_note,
            pending_link_note=current.pending_link_note,
            request_id=req_id,
        )
        db.add(new_version)
        db.flush()
        _copy_links_to_version(
            db,
            user_id=user.id,
            source_version_id=current.id,
            target_version_id=new_version.id,
        )
        db.flush()

        current_time = _current_time(now)
        detail = get_impulse_detail(
            db,
            user_id=user.id,
            impulse_public_id=impulse.public_id,
            now=current_time,
        )
        assert detail is not None
        response = detail.model_dump(mode="json")
        complete_financial_command(
            db,
            record=command.record,
            response_json=response,
            source_fact_public_id=new_version.public_id,
        )
        db.commit()
        return response
    except (FinancialCommandError, LocalDateTimeError) as exc:
        db.rollback()
        fail(exc.code, str(exc), getattr(exc, "http_status", 422))
    except IntegrityError as exc:
        db.rollback()
        _handle_integrity_error(exc)
    except HTTPException:
        db.rollback()
        raise


def archive_overdue_impulses(
    db: Session,
    *,
    user: User,
    data: ArchiveOverdue,
    idempotency_key: str | None,
    request_id: str | None,
    now: datetime | None = None,
) -> dict:
    tz_name = _require_user_timezone(user)
    try:
        lock_decision_owner(db, user_id=user.id)
        payload = data.model_dump(mode="json")
        command = begin_financial_command(
            db,
            user_id=user.id,
            scope=SCOPE_IMPULSE_ARCHIVE_OVERDUE,
            idempotency_key=idempotency_key,
            request_payload=payload,
        )
        if command.replay_response is not None:
            db.rollback()
            return command.replay_response

        current_time = _current_time(now)
        current_week = compute_week_window(current_time, tz_name)
        if data.week_start != current_week.week_start:
            fail("WEEK_CLOSED", "这一周已结束，请刷新到当前周后再归档", 409)

        req_id = financial_request_id(request_id, fallback=f"decision-archive:{uuid.uuid4()}")
        heads = (
            db.query(DecisionImpulse)
            .filter(DecisionImpulse.user_id == user.id)
            .order_by(DecisionImpulse.id.asc())
            .all()
        )
        archived_public_ids: list[str] = []
        last_version_public_id = f"archive:{current_week.week_start.isoformat()}"
        for head in heads:
            current = _latest_impulse_version(db, user_id=user.id, impulse_id=head.id)
            if current.status == "OPEN" and utc(current.cooldown_until) < utc(current_week.starts_at):
                new_version = DecisionImpulseVersion(
                    impulse_id=head.id,
                    user_id=user.id,
                    version_no=current.version_no + 1,
                    change_kind="ARCHIVE_UNREVIEWED",
                    reason=ARCHIVE_OVERDUE_REASON,
                    symbol=current.symbol,
                    market=current.market,
                    intended_action=current.intended_action,
                    trigger_type=current.trigger_type,
                    trigger_note=current.trigger_note,
                    intent_note=current.intent_note,
                    seen_price=current.seen_price,
                    seen_price_currency=current.seen_price_currency,
                    seen_price_source=current.seen_price_source,
                    cooldown_until=utc(current.cooldown_until),
                    status="ARCHIVED_UNREVIEWED",
                    review_judgement=current.review_judgement,
                    review_note=current.review_note,
                    pending_link_note=current.pending_link_note,
                    request_id=req_id,
                )
                db.add(new_version)
                db.flush()
                _copy_links_to_version(
                    db,
                    user_id=user.id,
                    source_version_id=current.id,
                    target_version_id=new_version.id,
                )
                archived_public_ids.append(head.public_id)
                last_version_public_id = new_version.public_id

        db.flush()
        response = ArchiveOverdueOut(
            week_start=current_week.week_start,
            archived_count=len(archived_public_ids),
            archived_impulse_public_ids=archived_public_ids,
        ).model_dump(mode="json")
        complete_financial_command(
            db,
            record=command.record,
            response_json=response,
            source_fact_public_id=last_version_public_id,
        )
        db.commit()
        return response
    except (FinancialCommandError, LocalDateTimeError) as exc:
        db.rollback()
        fail(exc.code, str(exc), getattr(exc, "http_status", 422))
    except IntegrityError as exc:
        db.rollback()
        _handle_integrity_error(exc)
    except HTTPException:
        db.rollback()
        raise


# ---------------------------------------------------------------------------
# 6-8: Manual price write commands
# ---------------------------------------------------------------------------


def create_manual_price(
    db: Session,
    *,
    user: User,
    impulse_public_id: str,
    data: ManualPriceCreate,
    idempotency_key: str | None,
    request_id: str | None,
    now: datetime | None = None,
) -> dict:
    tz_name = _require_user_timezone(user)
    impulse = _owned_impulse(db, user_id=user.id, impulse_public_id=impulse_public_id)
    try:
        lock_decision_owner(db, user_id=user.id)
        payload = data.model_dump(mode="json") | {"impulse_public_id": impulse.public_id}
        command = begin_financial_command(
            db,
            user_id=user.id,
            scope=SCOPE_MANUAL_PRICE_CREATE,
            idempotency_key=idempotency_key,
            request_payload=payload,
        )
        if command.replay_response is not None:
            db.rollback()
            return command.replay_response

        current = _latest_impulse_version(db, user_id=user.id, impulse_id=impulse.id)
        if current.status == "WITHDRAWN":
            fail("DECISION_INVALID_TRANSITION", "已撤回的冲动记录不能追加手动价格", 409)

        current_time = _current_time(now)
        _validate_manual_price_fields(data, tz_name=tz_name, now=current_time)

        evaluation_id = (
            _resolve_latest_better_price_evaluation_id(
                db,
                user=user,
                impulse_id=impulse.id,
            )
            if data.kind == "TOUCH_CONFIRMATION"
            else None
        )
        req_id = financial_request_id(request_id, fallback=f"decision-manual-price:{uuid.uuid4()}")
        row = DecisionManualPrice(
            user_id=user.id,
            impulse_id=impulse.id,
            kind=data.kind,
            observed_date=data.observed_date,
            price=data.price,
            currency=data.currency,
            touch_result=data.touch_result,
            evaluation_id=evaluation_id,
            source_note=data.source_note,
            revision_of_id=None,
            reason="",
            withdrawn=False,
            request_id=req_id,
        )
        db.add(row)
        db.flush()
        db.refresh(row)

        response = _serialize_manual_price_row(
            db,
            user_id=user.id,
            impulse=impulse,
            row=row,
        ).model_dump(mode="json")
        complete_financial_command(
            db,
            record=command.record,
            response_json=response,
            source_fact_public_id=row.public_id,
        )
        db.commit()
        return response
    except (FinancialCommandError, LocalDateTimeError) as exc:
        db.rollback()
        fail(exc.code, str(exc), getattr(exc, "http_status", 422))
    except IntegrityError as exc:
        db.rollback()
        _handle_integrity_error(exc)
    except HTTPException:
        db.rollback()
        raise


def revise_manual_price(
    db: Session,
    *,
    user: User,
    manual_price_public_id: str,
    data: ManualPriceRevision,
    idempotency_key: str | None,
    request_id: str | None,
    now: datetime | None = None,
) -> dict:
    tz_name = _require_user_timezone(user)
    target, impulse = _owned_manual_price(
        db,
        user_id=user.id,
        manual_price_public_id=manual_price_public_id,
    )
    try:
        lock_decision_owner(db, user_id=user.id)
        payload = data.model_dump(mode="json") | {"manual_price_public_id": target.public_id}
        command = begin_financial_command(
            db,
            user_id=user.id,
            scope=SCOPE_MANUAL_PRICE_REVISE,
            idempotency_key=idempotency_key,
            request_payload=payload,
        )
        if command.replay_response is not None:
            db.rollback()
            return command.replay_response

        current_impulse = _latest_impulse_version(db, user_id=user.id, impulse_id=impulse.id)
        if current_impulse.status == "WITHDRAWN":
            fail("DECISION_INVALID_TRANSITION", "已撤回的冲动记录不能修订手动价格", 409)

        if (
            db.query(DecisionManualPrice.id)
            .filter(DecisionManualPrice.revision_of_id == target.id)
            .first()
            is not None
        ):
            fail("DECISION_VERSION_CONFLICT", "该手动价格记录已有修订，请刷新后修订最新版本", 409)
        if target.withdrawn:
            fail("DECISION_INVALID_TRANSITION", "已撤回的手动价格记录不能修订", 409)

        current_time = _current_time(now)
        _validate_manual_price_fields(data, tz_name=tz_name, now=current_time)

        evaluation_id = (
            _resolve_latest_better_price_evaluation_id(
                db,
                user=user,
                impulse_id=impulse.id,
            )
            if data.kind == "TOUCH_CONFIRMATION"
            else None
        )
        req_id = financial_request_id(request_id, fallback=f"decision-manual-price-rev:{uuid.uuid4()}")
        row = DecisionManualPrice(
            user_id=user.id,
            impulse_id=impulse.id,
            kind=data.kind,
            observed_date=data.observed_date,
            price=data.price,
            currency=data.currency,
            touch_result=data.touch_result,
            evaluation_id=evaluation_id,
            source_note=data.source_note,
            revision_of_id=target.id,
            reason=data.reason,
            withdrawn=False,
            request_id=req_id,
        )
        db.add(row)
        db.flush()
        db.refresh(row)

        response = _serialize_manual_price_row(
            db,
            user_id=user.id,
            impulse=impulse,
            row=row,
        ).model_dump(mode="json")
        complete_financial_command(
            db,
            record=command.record,
            response_json=response,
            source_fact_public_id=row.public_id,
        )
        db.commit()
        return response
    except (FinancialCommandError, LocalDateTimeError) as exc:
        db.rollback()
        fail(exc.code, str(exc), getattr(exc, "http_status", 422))
    except IntegrityError as exc:
        db.rollback()
        _handle_integrity_error(exc)
    except HTTPException:
        db.rollback()
        raise


def withdraw_manual_price(
    db: Session,
    *,
    user: User,
    manual_price_public_id: str,
    data: ManualPriceWithdraw,
    idempotency_key: str | None,
    request_id: str | None,
) -> dict:
    _require_user_timezone(user)
    target, impulse = _owned_manual_price(
        db,
        user_id=user.id,
        manual_price_public_id=manual_price_public_id,
    )
    try:
        lock_decision_owner(db, user_id=user.id)
        payload = data.model_dump(mode="json") | {"manual_price_public_id": target.public_id}
        command = begin_financial_command(
            db,
            user_id=user.id,
            scope=SCOPE_MANUAL_PRICE_WITHDRAW,
            idempotency_key=idempotency_key,
            request_payload=payload,
        )
        if command.replay_response is not None:
            db.rollback()
            return command.replay_response

        if (
            db.query(DecisionManualPrice.id)
            .filter(DecisionManualPrice.revision_of_id == target.id)
            .first()
            is not None
        ):
            fail("DECISION_VERSION_CONFLICT", "该手动价格记录已有修订，请刷新后操作最新版本", 409)
        if target.withdrawn:
            fail("DECISION_INVALID_TRANSITION", "手动价格记录已经撤回", 409)

        req_id = financial_request_id(request_id, fallback=f"decision-manual-price-wd:{uuid.uuid4()}")
        row = DecisionManualPrice(
            user_id=user.id,
            impulse_id=impulse.id,
            kind=target.kind,
            observed_date=target.observed_date,
            price=target.price,
            currency=target.currency,
            touch_result=target.touch_result,
            evaluation_id=target.evaluation_id,
            source_note=target.source_note,
            revision_of_id=target.id,
            reason=data.reason,
            withdrawn=True,
            request_id=req_id,
        )
        db.add(row)
        db.flush()
        db.refresh(row)

        response = _serialize_manual_price_row(
            db,
            user_id=user.id,
            impulse=impulse,
            row=row,
        ).model_dump(mode="json")
        complete_financial_command(
            db,
            record=command.record,
            response_json=response,
            source_fact_public_id=row.public_id,
        )
        db.commit()
        return response
    except (FinancialCommandError, LocalDateTimeError) as exc:
        db.rollback()
        fail(exc.code, str(exc), getattr(exc, "http_status", 422))
    except IntegrityError as exc:
        db.rollback()
        _handle_integrity_error(exc)
    except HTTPException:
        db.rollback()
        raise


# ---------------------------------------------------------------------------
# 9-12: Weekly check write commands
# ---------------------------------------------------------------------------


def _assert_quick_mode_allowed(
    summary_model,
    *,
    improvement_action: str,
) -> None:
    reasons = list(summary_model.quick_eligible.blocking_reasons)
    if improvement_action not in {"KEEP", "NONE"}:
        reasons.append("IMPROVEMENT_REPLACE_NOT_ALLOWED")
    if reasons:
        fail(
            "WEEKLY_CHECK_QUICK_NOT_ALLOWED",
            "当前不满足一键完成周检条件",
            409,
            blocking_reasons=reasons,
        )


def create_weekly_check(
    db: Session,
    *,
    user: User,
    data: WeeklyCheckCreate,
    idempotency_key: str | None,
    request_id: str | None,
    now: datetime | None = None,
) -> dict:
    tz_name = _require_user_timezone(user)
    try:
        lock_decision_owner(db, user_id=user.id)
        payload = data.model_dump(mode="json")
        command = begin_financial_command(
            db,
            user_id=user.id,
            scope=SCOPE_WEEKLY_CREATE,
            idempotency_key=idempotency_key,
            request_payload=payload,
        )
        if command.replay_response is not None:
            db.rollback()
            return command.replay_response

        current_time = _current_time(now)
        current_week = compute_week_window(current_time, tz_name)
        if data.week_start != current_week.week_start:
            fail("WEEK_CLOSED", "这一周已结束，不能为非当前周创建周检", 409)

        existing = (
            db.query(WeeklyCheck.id)
            .filter(
                WeeklyCheck.user_id == user.id,
                WeeklyCheck.week_start == current_week.week_start,
            )
            .first()
        )
        if existing is not None:
            fail("WEEKLY_CHECK_EXISTS", "本周已有周检，请改用修订", 409)

        active_pair = _find_active_improvement(db, user_id=user.id)
        _validate_improvement_choice(data.improvement, active_pair=active_pair)

        summary_model, summary_snapshot = build_weekly_summary_snapshot_and_model(
            db,
            user=user,
            week=current_week,
            check=None,
            now=current_time,
        )
        if data.mode == "QUICK_NO_CHANGE":
            _assert_quick_mode_allowed(
                summary_model,
                improvement_action=data.improvement.action,
            )

        req_id = financial_request_id(request_id, fallback=f"decision-weekly:{uuid.uuid4()}")
        head = WeeklyCheck(
            user_id=user.id,
            week_start=current_week.week_start,
            timezone=current_week.timezone,
            starts_at=utc(current_week.starts_at),
            ends_at=utc(current_week.ends_at),
            request_id=req_id,
        )
        db.add(head)
        db.flush()

        improvement_id, active_imp_pub_id = _apply_improvement_choice(
            db,
            user_id=user.id,
            weekly_check_id=head.id,
            choice=data.improvement,
            active_pair=active_pair,
            request_id=req_id,
            supersede_reason=SUPERSEDE_DEFAULT_REASON,
        )
        summary_snapshot["active_improvement_public_id"] = active_imp_pub_id

        version = WeeklyCheckVersion(
            weekly_check_id=head.id,
            user_id=user.id,
            version_no=1,
            change_kind="CREATE",
            reason="",
            status="COMPLETED",
            completion_mode=data.mode,
            went_well=data.went_well,
            recurring_issue=data.recurring_issue,
            improvement_id=improvement_id,
            summary_snapshot=summary_snapshot,
            request_id=req_id,
        )
        db.add(version)
        db.flush()

        detail = get_weekly_check_detail(
            db,
            user_id=user.id,
            weekly_check_public_id=head.public_id,
        )
        assert detail is not None
        response = detail.model_dump(mode="json")
        complete_financial_command(
            db,
            record=command.record,
            response_json=response,
            source_fact_public_id=head.public_id,
        )
        db.commit()
        return response
    except (FinancialCommandError, LocalDateTimeError) as exc:
        db.rollback()
        fail(exc.code, str(exc), getattr(exc, "http_status", 422))
    except IntegrityError as exc:
        db.rollback()
        _handle_integrity_error(exc)
    except HTTPException:
        db.rollback()
        raise


def revise_weekly_check(
    db: Session,
    *,
    user: User,
    weekly_check_public_id: str,
    data: WeeklyCheckRevision,
    idempotency_key: str | None,
    request_id: str | None,
    now: datetime | None = None,
) -> dict:
    _require_user_timezone(user)
    head = _owned_weekly_check(
        db,
        user_id=user.id,
        weekly_check_public_id=weekly_check_public_id,
    )
    try:
        lock_decision_owner(db, user_id=user.id)
        payload = data.model_dump(mode="json") | {"weekly_check_public_id": head.public_id}
        command = begin_financial_command(
            db,
            user_id=user.id,
            scope=SCOPE_WEEKLY_REVISE,
            idempotency_key=idempotency_key,
            request_payload=payload,
        )
        if command.replay_response is not None:
            db.rollback()
            return command.replay_response

        current = _latest_weekly_check_version(
            db,
            user_id=user.id,
            weekly_check_id=head.id,
        )
        if current.version_no != data.expected_version:
            fail("DECISION_VERSION_CONFLICT", "周检版本已变化，请刷新后重试", 409)
        if current.status != "COMPLETED":
            fail("DECISION_INVALID_TRANSITION", "已撤回的周检请先恢复后再修订", 409)

        active_pair = _find_active_improvement(db, user_id=user.id)
        _validate_improvement_choice(data.improvement, active_pair=active_pair)

        current_time = _current_time(now)
        frozen_week = WeekBoundsOut(
            week_start=head.week_start,
            timezone=head.timezone,
            starts_at=utc(head.starts_at),
            ends_at=utc(head.ends_at),
        )
        summary_model, summary_snapshot = build_weekly_summary_snapshot_and_model(
            db,
            user=user,
            week=frozen_week,
            check=None,
            now=current_time,
        )
        if data.mode == "QUICK_NO_CHANGE":
            _assert_quick_mode_allowed(
                summary_model,
                improvement_action=data.improvement.action,
            )

        req_id = financial_request_id(request_id, fallback=f"decision-weekly-revise:{uuid.uuid4()}")
        improvement_id, active_imp_pub_id = _apply_improvement_choice(
            db,
            user_id=user.id,
            weekly_check_id=head.id,
            choice=data.improvement,
            active_pair=active_pair,
            request_id=req_id,
            supersede_reason=data.reason,
        )
        summary_snapshot["active_improvement_public_id"] = active_imp_pub_id

        new_version = WeeklyCheckVersion(
            weekly_check_id=head.id,
            user_id=user.id,
            version_no=current.version_no + 1,
            change_kind="REVISE",
            reason=data.reason,
            status="COMPLETED",
            completion_mode=data.mode,
            went_well=data.went_well,
            recurring_issue=data.recurring_issue,
            improvement_id=improvement_id,
            summary_snapshot=summary_snapshot,
            request_id=req_id,
        )
        db.add(new_version)
        db.flush()

        detail = get_weekly_check_detail(
            db,
            user_id=user.id,
            weekly_check_public_id=head.public_id,
        )
        assert detail is not None
        response = detail.model_dump(mode="json")
        complete_financial_command(
            db,
            record=command.record,
            response_json=response,
            source_fact_public_id=new_version.public_id,
        )
        db.commit()
        return response
    except (FinancialCommandError, LocalDateTimeError) as exc:
        db.rollback()
        fail(exc.code, str(exc), getattr(exc, "http_status", 422))
    except IntegrityError as exc:
        db.rollback()
        _handle_integrity_error(exc)
    except HTTPException:
        db.rollback()
        raise


def withdraw_weekly_check(
    db: Session,
    *,
    user: User,
    weekly_check_public_id: str,
    data: Withdraw,
    idempotency_key: str | None,
    request_id: str | None,
    now: datetime | None = None,
) -> dict:
    _require_user_timezone(user)
    head = _owned_weekly_check(
        db,
        user_id=user.id,
        weekly_check_public_id=weekly_check_public_id,
    )
    try:
        lock_decision_owner(db, user_id=user.id)
        payload = data.model_dump(mode="json") | {"weekly_check_public_id": head.public_id}
        command = begin_financial_command(
            db,
            user_id=user.id,
            scope=SCOPE_WEEKLY_WITHDRAW,
            idempotency_key=idempotency_key,
            request_payload=payload,
        )
        if command.replay_response is not None:
            db.rollback()
            return command.replay_response

        current = _latest_weekly_check_version(
            db,
            user_id=user.id,
            weekly_check_id=head.id,
        )
        if current.version_no != data.expected_version:
            fail("DECISION_VERSION_CONFLICT", "周检版本已变化，请刷新后重试", 409)
        if current.status == "WITHDRAWN":
            fail("DECISION_INVALID_TRANSITION", "周检记录已经撤回", 409)

        current_time = _current_time(now)
        frozen_week = WeekBoundsOut(
            week_start=head.week_start,
            timezone=head.timezone,
            starts_at=utc(head.starts_at),
            ends_at=utc(head.ends_at),
        )
        _model, summary_snapshot = build_weekly_summary_snapshot_and_model(
            db,
            user=user,
            week=frozen_week,
            check=None,
            now=current_time,
        )

        req_id = financial_request_id(request_id, fallback=f"decision-weekly-withdraw:{uuid.uuid4()}")
        new_version = WeeklyCheckVersion(
            weekly_check_id=head.id,
            user_id=user.id,
            version_no=current.version_no + 1,
            change_kind="WITHDRAW",
            reason=data.reason,
            status="WITHDRAWN",
            completion_mode=current.completion_mode,
            went_well=current.went_well,
            recurring_issue=current.recurring_issue,
            improvement_id=current.improvement_id,
            summary_snapshot=summary_snapshot,
            request_id=req_id,
        )
        db.add(new_version)
        db.flush()

        detail = get_weekly_check_detail(
            db,
            user_id=user.id,
            weekly_check_public_id=head.public_id,
        )
        assert detail is not None
        response = detail.model_dump(mode="json")
        complete_financial_command(
            db,
            record=command.record,
            response_json=response,
            source_fact_public_id=new_version.public_id,
        )
        db.commit()
        return response
    except (FinancialCommandError, LocalDateTimeError) as exc:
        db.rollback()
        fail(exc.code, str(exc), getattr(exc, "http_status", 422))
    except IntegrityError as exc:
        db.rollback()
        _handle_integrity_error(exc)
    except HTTPException:
        db.rollback()
        raise


def restore_weekly_check(
    db: Session,
    *,
    user: User,
    weekly_check_public_id: str,
    data: WeeklyCheckRestore,
    idempotency_key: str | None,
    request_id: str | None,
    now: datetime | None = None,
) -> dict:
    _require_user_timezone(user)
    head = _owned_weekly_check(
        db,
        user_id=user.id,
        weekly_check_public_id=weekly_check_public_id,
    )
    try:
        lock_decision_owner(db, user_id=user.id)
        payload = data.model_dump(mode="json") | {"weekly_check_public_id": head.public_id}
        command = begin_financial_command(
            db,
            user_id=user.id,
            scope=SCOPE_WEEKLY_RESTORE,
            idempotency_key=idempotency_key,
            request_payload=payload,
        )
        if command.replay_response is not None:
            db.rollback()
            return command.replay_response

        current = _latest_weekly_check_version(
            db,
            user_id=user.id,
            weekly_check_id=head.id,
        )
        if current.version_no != data.expected_version:
            fail("DECISION_VERSION_CONFLICT", "周检版本已变化，请刷新后重试", 409)
        if current.status != "WITHDRAWN":
            fail("DECISION_INVALID_TRANSITION", "只有已撤回的周检可以恢复", 409)

        current_time = _current_time(now)
        frozen_week = WeekBoundsOut(
            week_start=head.week_start,
            timezone=head.timezone,
            starts_at=utc(head.starts_at),
            ends_at=utc(head.ends_at),
        )
        _model, summary_snapshot = build_weekly_summary_snapshot_and_model(
            db,
            user=user,
            week=frozen_week,
            check=None,
            now=current_time,
        )
        active_pair = _find_active_improvement(db, user_id=user.id)
        improvement_id = active_pair[0].id if active_pair is not None else None
        summary_snapshot["active_improvement_public_id"] = (
            active_pair[0].public_id if active_pair is not None else None
        )

        req_id = financial_request_id(request_id, fallback=f"decision-weekly-restore:{uuid.uuid4()}")
        new_version = WeeklyCheckVersion(
            weekly_check_id=head.id,
            user_id=user.id,
            version_no=current.version_no + 1,
            change_kind="RESTORE",
            reason=data.reason,
            status="COMPLETED",
            completion_mode=current.completion_mode,
            went_well=current.went_well,
            recurring_issue=current.recurring_issue,
            improvement_id=improvement_id,
            summary_snapshot=summary_snapshot,
            request_id=req_id,
        )
        db.add(new_version)
        db.flush()

        detail = get_weekly_check_detail(
            db,
            user_id=user.id,
            weekly_check_public_id=head.public_id,
        )
        assert detail is not None
        response = detail.model_dump(mode="json")
        complete_financial_command(
            db,
            record=command.record,
            response_json=response,
            source_fact_public_id=new_version.public_id,
        )
        db.commit()
        return response
    except (FinancialCommandError, LocalDateTimeError) as exc:
        db.rollback()
        fail(exc.code, str(exc), getattr(exc, "http_status", 422))
    except IntegrityError as exc:
        db.rollback()
        _handle_integrity_error(exc)
    except HTTPException:
        db.rollback()
        raise


# ---------------------------------------------------------------------------
# 13-14: Improvement write commands
# ---------------------------------------------------------------------------


def revise_improvement(
    db: Session,
    *,
    user: User,
    improvement_public_id: str,
    data: ImprovementRevision,
    idempotency_key: str | None,
    request_id: str | None,
) -> dict:
    _require_user_timezone(user)
    item = _owned_improvement(
        db,
        user_id=user.id,
        improvement_public_id=improvement_public_id,
    )
    try:
        lock_decision_owner(db, user_id=user.id)
        payload = data.model_dump(mode="json") | {"improvement_public_id": item.public_id}
        command = begin_financial_command(
            db,
            user_id=user.id,
            scope=SCOPE_IMPROVEMENT_REVISE,
            idempotency_key=idempotency_key,
            request_payload=payload,
        )
        if command.replay_response is not None:
            db.rollback()
            return command.replay_response

        current = _latest_improvement_version(
            db,
            user_id=user.id,
            improvement_item_id=item.id,
        )
        if current.version_no != data.expected_version:
            fail("DECISION_VERSION_CONFLICT", "改进项版本已变化，请刷新后重试", 409)
        if current.status != "ACTIVE":
            fail("DECISION_INVALID_TRANSITION", "只有当前活跃改进项可以修订文字", 409)

        req_id = financial_request_id(request_id, fallback=f"decision-improvement-rev:{uuid.uuid4()}")
        new_version = ImprovementItemVersion(
            improvement_item_id=item.id,
            user_id=user.id,
            version_no=current.version_no + 1,
            change_kind="REVISE",
            status="ACTIVE",
            text=data.text,
            reason=data.reason,
            superseded_by_id=None,
            request_id=req_id,
        )
        db.add(new_version)
        db.flush()

        detail = get_improvement_detail(
            db,
            user_id=user.id,
            improvement_public_id=item.public_id,
        )
        assert detail is not None
        response = detail.model_dump(mode="json")
        complete_financial_command(
            db,
            record=command.record,
            response_json=response,
            source_fact_public_id=new_version.public_id,
        )
        db.commit()
        return response
    except (FinancialCommandError, LocalDateTimeError) as exc:
        db.rollback()
        fail(exc.code, str(exc), getattr(exc, "http_status", 422))
    except IntegrityError as exc:
        db.rollback()
        _handle_integrity_error(exc)
    except HTTPException:
        db.rollback()
        raise


def withdraw_improvement(
    db: Session,
    *,
    user: User,
    improvement_public_id: str,
    data: Withdraw,
    idempotency_key: str | None,
    request_id: str | None,
) -> dict:
    _require_user_timezone(user)
    item = _owned_improvement(
        db,
        user_id=user.id,
        improvement_public_id=improvement_public_id,
    )
    try:
        lock_decision_owner(db, user_id=user.id)
        payload = data.model_dump(mode="json") | {"improvement_public_id": item.public_id}
        command = begin_financial_command(
            db,
            user_id=user.id,
            scope=SCOPE_IMPROVEMENT_WITHDRAW,
            idempotency_key=idempotency_key,
            request_payload=payload,
        )
        if command.replay_response is not None:
            db.rollback()
            return command.replay_response

        current = _latest_improvement_version(
            db,
            user_id=user.id,
            improvement_item_id=item.id,
        )
        if current.version_no != data.expected_version:
            fail("DECISION_VERSION_CONFLICT", "改进项版本已变化，请刷新后重试", 409)
        if current.status != "ACTIVE":
            fail("DECISION_INVALID_TRANSITION", "只有当前活跃改进项可以撤回", 409)

        req_id = financial_request_id(request_id, fallback=f"decision-improvement-wd:{uuid.uuid4()}")
        new_version = ImprovementItemVersion(
            improvement_item_id=item.id,
            user_id=user.id,
            version_no=current.version_no + 1,
            change_kind="WITHDRAW",
            status="WITHDRAWN",
            text=current.text,
            reason=data.reason,
            superseded_by_id=None,
            request_id=req_id,
        )
        db.add(new_version)
        db.flush()

        detail = get_improvement_detail(
            db,
            user_id=user.id,
            improvement_public_id=item.public_id,
        )
        assert detail is not None
        response = detail.model_dump(mode="json")
        complete_financial_command(
            db,
            record=command.record,
            response_json=response,
            source_fact_public_id=new_version.public_id,
        )
        db.commit()
        return response
    except (FinancialCommandError, LocalDateTimeError) as exc:
        db.rollback()
        fail(exc.code, str(exc), getattr(exc, "http_status", 422))
    except IntegrityError as exc:
        db.rollback()
        _handle_integrity_error(exc)
    except HTTPException:
        db.rollback()
        raise
