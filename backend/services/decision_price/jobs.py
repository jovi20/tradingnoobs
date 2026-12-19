"""Background backfill producer, worker handler, and reference-asset persistence
for PJ-006 decision price evidence.

Key invariants:
- Capability-gated by ``RuntimeCapability.DECISION_PRICE_EVIDENCE``; when
  disabled, producer/definition/handler perform zero writes.
- Deduplicated once per New York trading day via a system-owned
  ``IdempotencyKey`` (``user_id=NULL``, ``ttl=None``) covering all ``JobRun``
  statuses (QUEUED, RUNNING, SUCCEEDED, FAILED, CANCELLED).
- Never retries paid/external providers within a run; max_attempts=1.
- Never overwrites already-persisted daily bars; only passes missing dates to
  ``MarketDataRepository.upsert_daily_bars``.
- Reference assets use ``canonical_code='DPE1:{market}:{provider_symbol}'``
  and ``asset_type='PRICE_REFERENCE'`` without creating ``TradeInstrument``.
- Appends results only to ``decision_price_evaluations`` (never mutates
  positions, events, ledger, snapshots, or journal entries).
"""
from __future__ import annotations

from collections import defaultdict
from datetime import date, datetime, time, timedelta, timezone
from typing import Any
from zoneinfo import ZoneInfo

import httpx
from sqlalchemy import func
from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import Session

from models import (
    AssetMaster,
    DecisionImpulse,
    DecisionImpulseVersion,
    DecisionPriceEvaluation,
    JobDefinition,
    JobRun,
    JobRunStatus,
    MarketDataWatermark,
    PriceBarDaily,
)
from release_profile import RuntimeCapability
from routers.disabled_capabilities import raise_feature_disabled
from services.capability_service import is_effective_capability_enabled
from services.decision_price.clients import (
    ADJUSTMENT_RAW,
    ADJUSTMENT_SPLIT_ADJ,
    DailyBarData,
    DailyBarsFetchResult,
    FetchStatus,
    FinnhubCircuitBreaker,
    PROVIDER_BINANCE,
    PROVIDER_FINNHUB,
    PROVIDER_YAHOO,
    SPLIT_STATUS_FETCH_FAILED,
    SPLIT_STATUS_NOT_APPLICABLE,
    SPLIT_STATUS_OK,
    SplitEventData,
    fetch_binance_daily_bars,
    fetch_us_daily_bars,
    fetch_yahoo_split_events,
    get_default_finnhub_circuit_breaker,
    normalize_binance_symbol,
    normalize_us_symbol,
)
from services.decision_price.credentials import resolve_finnhub_api_key
from services.decision_price.evaluate import (
    BarInput,
    KIND_BETTER_PRICE,
    KIND_OUTCOME_30D,
    KIND_OUTCOME_7D,
    PriceEvaluationResult,
    better_price_window_end,
    compute_backfill_window,
    direction_for_intended_action,
    evaluate_better_price,
    evaluate_outcome,
    is_terminal_result,
    last_closed_trading_date,
    outcome_target_date,
    should_stop_reevaluating,
)
from services.idempotency_service import (
    begin_idempotent_request,
    complete_idempotent_request,
)
from services.market_data_repository import MarketDataRepository
from services.market_session_calendar import expected_daily_sessions


DECISION_PRICE_QUEUE = "decision_price"
DAILY_BACKFILL_JOB_KEY = "decision_price_evidence.daily_backfill"
DAILY_BACKFILL_IDEMPOTENCY_SCOPE = "decision-price.daily-backfill.v1"

WATERMARK_DATA_TYPE = "DECISION_DAILY_BAR"
REFERENCE_ASSET_TYPE = "PRICE_REFERENCE"
DPE_PROVIDERS = (PROVIDER_FINNHUB, PROVIDER_YAHOO, PROVIDER_BINANCE)
US_DPE_PROVIDERS = (PROVIDER_FINNHUB, PROVIDER_YAHOO)

NY_TZ = ZoneInfo("America/New_York")
NY_BACKFILL_CUTOFF = time(18, 30)
BASE_LOOKBACK_DAYS = 60
EVALUATION_GRACE_DAYS = 10


def _as_utc(value: datetime | None) -> datetime:
    current = value or datetime.now(timezone.utc)
    if current.tzinfo is None:
        return current.replace(tzinfo=timezone.utc)
    return current.astimezone(timezone.utc)


def _require_decision_price_capability(db: Session) -> None:
    if not is_effective_capability_enabled(db, RuntimeCapability.DECISION_PRICE_EVIDENCE):
        raise_feature_disabled(RuntimeCapability.DECISION_PRICE_EVIDENCE.value)


def provider_symbol_for_market(market: str, symbol: str) -> str:
    normalized_market = str(market or "").strip().upper()
    if normalized_market == "US":
        return normalize_us_symbol(symbol)
    if normalized_market == "CRYPTO":
        return normalize_binance_symbol(symbol)
    raise ValueError(f"Unsupported price evidence market: {market!r}")


def reference_canonical_code(market: str, provider_symbol: str) -> str:
    return f"DPE1:{market.upper()}:{provider_symbol.upper()}"


def find_price_reference_asset(
    db: Session,
    *,
    market: str,
    symbol: str,
) -> AssetMaster | None:
    """Read-only lookup for a ``DPE1:`` reference asset (never creates rows)."""
    normalized_market = str(market or "").strip().upper()
    if normalized_market not in ("US", "CRYPTO"):
        return None
    try:
        provider_symbol = provider_symbol_for_market(normalized_market, symbol)
    except ValueError:
        return None
    canonical = reference_canonical_code(normalized_market, provider_symbol)
    return (
        db.query(AssetMaster)
        .filter(AssetMaster.canonical_code == canonical)
        .first()
    )


def resolve_or_create_price_reference_asset(
    db: Session,
    *,
    market: str,
    symbol: str,
    provider_symbol: str | None = None,
) -> AssetMaster:
    """Idempotently resolve/create a ``DPE1:`` reference ``AssetMaster`` row.

    Never creates ``TradeInstrument`` and never collides with ``JRN1:`` journal
    instrument identity resolution.
    """
    normalized_market = str(market or "").strip().upper()
    resolved_provider_symbol = provider_symbol or provider_symbol_for_market(
        normalized_market, symbol
    )
    canonical = reference_canonical_code(normalized_market, resolved_provider_symbol)
    existing = (
        db.query(AssetMaster)
        .filter(AssetMaster.canonical_code == canonical)
        .first()
    )
    if existing is not None:
        return existing

    quote_currency = "USD" if normalized_market == "US" else "USDT"
    candidate = AssetMaster(
        canonical_code=canonical,
        display_symbol=resolved_provider_symbol,
        name=resolved_provider_symbol,
        asset_type=REFERENCE_ASSET_TYPE,
        quote_currency=quote_currency,
        status="ACTIVE",
        metadata_json={
            "decision_price_reference": {
                "market": normalized_market,
                "provider_symbol": resolved_provider_symbol,
                "symbol": str(symbol or "").strip().upper(),
            }
        },
    )
    try:
        with db.begin_nested():
            db.add(candidate)
            db.flush()
        return candidate
    except IntegrityError:
        return (
            db.query(AssetMaster)
            .filter(AssetMaster.canonical_code == canonical)
            .one()
        )


def ensure_backfill_definition(db: Session) -> JobDefinition:
    """Idempotently ensure the ``decision_price_evidence.daily_backfill`` job definition."""
    _require_decision_price_capability(db)
    existing = (
        db.query(JobDefinition)
        .filter(JobDefinition.key == DAILY_BACKFILL_JOB_KEY)
        .first()
    )
    if existing is not None:
        return existing

    definition = JobDefinition(
        key=DAILY_BACKFILL_JOB_KEY,
        display_name="Decision Price Evidence Daily Backfill",
        description=(
            "Backfill closed daily OHLC bars and evaluate PJ-006 decision price evidence."
        ),
        queue_name=DECISION_PRICE_QUEUE,
        retry_policy={"max_attempts": 1},
        timeout_seconds=300,
        is_active=True,
    )
    try:
        with db.begin_nested():
            db.add(definition)
            db.flush()
        return definition
    except IntegrityError:
        return (
            db.query(JobDefinition)
            .filter(JobDefinition.key == DAILY_BACKFILL_JOB_KEY)
            .one()
        )


def maybe_enqueue_daily_backfill(
    db: Session,
    now: datetime | None = None,
) -> JobRun | None:
    """Enqueue the daily decision-price backfill once per NY date after 18:30 ET.

    Returns ``None`` with zero writes when ``DECISION_PRICE_EVIDENCE`` is
    disabled, before 18:30 America/New_York, or when today's NY date has
    already been enqueued (regardless of whether that run is queued, running,
    succeeded, failed, or cancelled).
    """
    if not is_effective_capability_enabled(db, RuntimeCapability.DECISION_PRICE_EVIDENCE):
        return None

    current_utc = _as_utc(now)
    ny_now = current_utc.astimezone(NY_TZ)
    if ny_now.time() < NY_BACKFILL_CUTOFF:
        return None

    ny_date_key = ny_now.date().isoformat()
    begin_result = begin_idempotent_request(
        db,
        scope=DAILY_BACKFILL_IDEMPOTENCY_SCOPE,
        key=ny_date_key,
        request_payload={
            "scope": DAILY_BACKFILL_IDEMPOTENCY_SCOPE,
            "ny_date": ny_date_key,
        },
        now=current_utc,
        ttl_seconds=None,
        user_id=None,
    )
    if not begin_result.created:
        return None

    definition = ensure_backfill_definition(db)
    job_run = JobRun(
        user_id=None,
        job_definition_id=definition.id,
        idempotency_key=f"{DAILY_BACKFILL_IDEMPOTENCY_SCOPE}:{ny_date_key}",
        status=JobRunStatus.QUEUED,
        priority=0,
        payload={
            "ny_date": ny_date_key,
            "triggered_at": current_utc.isoformat().replace("+00:00", "Z"),
            "business_locks": [
                {
                    "scope": DAILY_BACKFILL_JOB_KEY,
                    "resource_key": ny_date_key,
                    "ttl_seconds": 300,
                }
            ],
        },
        max_attempts=1,
        queue_name=DECISION_PRICE_QUEUE,
        next_run_at=current_utc,
    )
    db.add(job_run)
    db.flush()

    begin_result.record.job_run_id = job_run.id
    complete_idempotent_request(
        db,
        record=begin_result.record,
        response_json={
            "job_run_public_id": job_run.public_id,
            "ny_date": ny_date_key,
        },
        now=current_utc,
        source_fact_public_id=job_run.public_id,
    )
    return job_run


def _format_fetch_error(result: DailyBarsFetchResult) -> str:
    detail = result.error_code or result.error_message or "UNKNOWN"
    return f"{result.status.value}:{detail}"


def _clear_stale_watermark_error(
    repo: MarketDataRepository,
    *,
    asset_id: int,
    provider: str,
) -> None:
    existing = repo.get_watermark(
        asset_id=asset_id,
        data_type=WATERMARK_DATA_TYPE,
        provider=provider,
    )
    if existing is not None and existing.last_error is not None:
        repo.upsert_watermark(
            asset_id=asset_id,
            data_type=WATERMARK_DATA_TYPE,
            provider=provider,
            last_error=None,
        )


def _load_active_impulses_with_current_version(
    db: Session,
) -> list[tuple[DecisionImpulse, DecisionImpulseVersion]]:
    latest_subq = (
        db.query(
            DecisionImpulseVersion.impulse_id.label("impulse_id"),
            func.max(DecisionImpulseVersion.version_no).label("max_version_no"),
        )
        .group_by(DecisionImpulseVersion.impulse_id)
        .subquery()
    )
    rows = (
        db.query(DecisionImpulse, DecisionImpulseVersion)
        .join(
            latest_subq,
            DecisionImpulse.id == latest_subq.c.impulse_id,
        )
        .join(
            DecisionImpulseVersion,
            (DecisionImpulseVersion.impulse_id == latest_subq.c.impulse_id)
            & (DecisionImpulseVersion.version_no == latest_subq.c.max_version_no)
            & (DecisionImpulseVersion.user_id == DecisionImpulse.user_id),
        )
        .filter(DecisionImpulseVersion.status != "WITHDRAWN")
        .order_by(DecisionImpulse.id.asc())
        .all()
    )
    return [(head, version) for head, version in rows]


def _load_latest_evaluations_by_impulse_kind(
    db: Session,
    impulse_ids: list[int],
) -> dict[tuple[int, str], DecisionPriceEvaluation]:
    if not impulse_ids:
        return {}
    rows = (
        db.query(DecisionPriceEvaluation)
        .filter(DecisionPriceEvaluation.impulse_id.in_(impulse_ids))
        .order_by(DecisionPriceEvaluation.id.asc())
        .all()
    )
    latest: dict[tuple[int, str], DecisionPriceEvaluation] = {}
    for row in rows:
        latest[(row.impulse_id, row.kind)] = row
    return latest


def _impulse_is_in_scope(
    head: DecisionImpulse,
    current: DecisionImpulseVersion,
    *,
    effective_now: datetime,
) -> bool:
    occurred_utc = _as_utc(head.occurred_at)
    base_cutoff = effective_now - timedelta(days=BASE_LOOKBACK_DAYS)
    if occurred_utc >= base_cutoff:
        return True

    market = str(current.market or "").upper()
    if market not in ("US", "CRYPTO"):
        return False

    d1 = better_price_window_end(market, _as_utc(current.cooldown_until))
    if d1 is None:
        return False
    as_of_date = (
        effective_now.astimezone(NY_TZ).date()
        if market == "US"
        else effective_now.date()
    )
    return not should_stop_reevaluating(d1, as_of_date, grace_days=EVALUATION_GRACE_DAYS)


def _pending_kinds_for_impulse(
    head: DecisionImpulse,
    current: DecisionImpulseVersion,
    *,
    latest_evals: dict[tuple[int, str], DecisionPriceEvaluation],
    effective_now: datetime,
) -> list[str]:
    market = str(current.market or "").upper()
    as_of_date = (
        effective_now.astimezone(NY_TZ).date()
        if market == "US"
        else effective_now.date()
    )
    candidates: list[tuple[str, date | None]] = []
    if direction_for_intended_action(current.intended_action) is not None:
        candidates.append(
            (
                KIND_BETTER_PRICE,
                better_price_window_end(market, _as_utc(current.cooldown_until))
                if market in ("US", "CRYPTO")
                else None,
            )
        )
    candidates.append(
        (
            KIND_OUTCOME_7D,
            outcome_target_date(market, _as_utc(head.occurred_at), 7)
            if market in ("US", "CRYPTO")
            else None,
        )
    )
    candidates.append(
        (
            KIND_OUTCOME_30D,
            outcome_target_date(market, _as_utc(head.occurred_at), 30)
            if market in ("US", "CRYPTO")
            else None,
        )
    )

    pending: list[str] = []
    for kind, window_end in candidates:
        existing = latest_evals.get((head.id, kind))
        if existing is not None:
            if is_terminal_result(existing.result):
                continue
            if market in ("US", "CRYPTO") and should_stop_reevaluating(
                window_end, as_of_date, grace_days=EVALUATION_GRACE_DAYS
            ):
                continue
        pending.append(kind)
    return pending


def _persist_missing_bars(
    repo: MarketDataRepository,
    *,
    asset_id: int,
    provider: str,
    adjustment_mode: str,
    currency: str | None,
    bars: tuple[DailyBarData, ...],
    existing_dates: set[date],
    received_at: datetime,
) -> int:
    missing_only = [bar for bar in bars if bar.trading_date not in existing_dates]
    if missing_only:
        repo.upsert_daily_bars(
            asset_id=asset_id,
            provider=provider,
            adjustment_mode=adjustment_mode,
            currency=currency,
            received_at=received_at,
            bars=[bar.to_repository_row() for bar in missing_only],
        )
        for bar in missing_only:
            existing_dates.add(bar.trading_date)
    if bars:
        dates = [bar.trading_date for bar in bars]
        repo.upsert_watermark(
            asset_id=asset_id,
            data_type=WATERMARK_DATA_TYPE,
            provider=provider,
            covered_from=min(dates),
            covered_to=max(dates),
            last_success_at=received_at,
            last_error=None,
        )
    return len(missing_only)


def _append_evaluation_if_new(
    db: Session,
    *,
    head: DecisionImpulse,
    evaluation: PriceEvaluationResult,
    job_run_public_id: str,
) -> bool:
    existing = (
        db.query(DecisionPriceEvaluation.id)
        .filter(
            DecisionPriceEvaluation.impulse_id == head.id,
            DecisionPriceEvaluation.kind == evaluation.kind,
            DecisionPriceEvaluation.inputs_hash == evaluation.inputs_hash,
        )
        .first()
    )
    if existing is not None:
        return False

    row = DecisionPriceEvaluation(
        user_id=head.user_id,
        impulse_id=head.id,
        impulse_version_no=evaluation.impulse_version_no,
        kind=evaluation.kind,
        result=evaluation.result,
        reason_code=evaluation.reason_code,
        algorithm=evaluation.algorithm,
        evaluation_snapshot=evaluation.evaluation_snapshot,
        inputs_hash=evaluation.inputs_hash,
        job_run_public_id=job_run_public_id,
    )
    try:
        with db.begin_nested():
            db.add(row)
            db.flush()
        return True
    except IntegrityError:
        return False


def _latest_watermark_success(
    db: Session,
    *,
    asset_id: int,
    providers: tuple[str, ...],
) -> datetime | None:
    rows = (
        db.query(MarketDataWatermark)
        .filter(
            MarketDataWatermark.asset_id == asset_id,
            MarketDataWatermark.data_type == WATERMARK_DATA_TYPE,
            MarketDataWatermark.provider.in_(providers),
            MarketDataWatermark.last_success_at.is_not(None),
        )
        .all()
    )
    if not rows:
        return None
    return max(_as_utc(row.last_success_at) for row in rows if row.last_success_at is not None)


def _evaluate_impulse_kinds(
    db: Session,
    *,
    head: DecisionImpulse,
    current: DecisionImpulseVersion,
    pending_kinds: list[str],
    bars: list[BarInput],
    last_closed: date | None,
    split_events: tuple[SplitEventData, ...],
    split_status: str,
    watermark_last_success_at: datetime | None,
    job_run_public_id: str,
) -> int:
    written = 0
    for kind in pending_kinds:
        eval_result: PriceEvaluationResult | None = None
        if kind == KIND_BETTER_PRICE:
            eval_result = evaluate_better_price(
                market=current.market,
                intended_action=current.intended_action,
                seen_price=current.seen_price,
                seen_price_currency=current.seen_price_currency,
                occurred_at=_as_utc(head.occurred_at),
                cooldown_until=_as_utc(current.cooldown_until),
                bars=bars,
                last_closed_date=last_closed,
                split_events=split_events,
                split_status=split_status,
                impulse_version_no=current.version_no,
                watermark_last_success_at=watermark_last_success_at,
            )
        elif kind == KIND_OUTCOME_7D:
            eval_result = evaluate_outcome(
                market=current.market,
                horizon_days=7,
                seen_price=current.seen_price,
                seen_price_currency=current.seen_price_currency,
                occurred_at=_as_utc(head.occurred_at),
                bars=bars,
                last_closed_date=last_closed,
                split_events=split_events,
                split_status=split_status,
                impulse_version_no=current.version_no,
                watermark_last_success_at=watermark_last_success_at,
            )
        elif kind == KIND_OUTCOME_30D:
            eval_result = evaluate_outcome(
                market=current.market,
                horizon_days=30,
                seen_price=current.seen_price,
                seen_price_currency=current.seen_price_currency,
                occurred_at=_as_utc(head.occurred_at),
                bars=bars,
                last_closed_date=last_closed,
                split_events=split_events,
                split_status=split_status,
                impulse_version_no=current.version_no,
                watermark_last_success_at=watermark_last_success_at,
            )
        if eval_result is not None and _append_evaluation_if_new(
            db,
            head=head,
            evaluation=eval_result,
            job_run_public_id=job_run_public_id,
        ):
            written += 1
    return written


def run_daily_backfill_job(
    db: Session,
    job_run: JobRun,
    *,
    now: datetime | None = None,
    http_client: httpx.Client | None = None,
    circuit_breaker: FinnhubCircuitBreaker | None = None,
) -> dict[str, Any]:
    """Execute the daily decision-price backfill and evaluation pass."""
    _require_decision_price_capability(db)

    effective_now = _as_utc(now or job_run.started_at or datetime.now(timezone.utc))
    repo = MarketDataRepository(db)
    breaker = circuit_breaker or get_default_finnhub_circuit_breaker()

    all_active = _load_active_impulses_with_current_version(db)
    in_scope = [
        (head, current)
        for head, current in all_active
        if _impulse_is_in_scope(head, current, effective_now=effective_now)
    ]
    latest_evals = _load_latest_evaluations_by_impulse_kind(
        db, [head.id for head, _current in in_scope]
    )

    supported_groups: dict[
        tuple[str, str], list[tuple[DecisionImpulse, DecisionImpulseVersion, list[str]]]
    ] = defaultdict(list)
    unsupported_items: list[tuple[DecisionImpulse, DecisionImpulseVersion, list[str]]] = []

    for head, current in in_scope:
        pending_kinds = _pending_kinds_for_impulse(
            head,
            current,
            latest_evals=latest_evals,
            effective_now=effective_now,
        )
        if not pending_kinds:
            continue

        market = str(current.market or "").upper()
        if market in ("US", "CRYPTO"):
            try:
                prov_symbol = provider_symbol_for_market(market, current.symbol)
            except ValueError:
                unsupported_items.append((head, current, pending_kinds))
                continue
            supported_groups[(market, prov_symbol)].append((head, current, pending_kinds))
        else:
            unsupported_items.append((head, current, pending_kinds))

    key_resolution = resolve_finnhub_api_key(db)
    finnhub_api_key = key_resolution.api_key
    finnhub_key_error = key_resolution.error_code

    symbols_processed = 0
    impulses_evaluated = 0
    evaluations_written = 0
    bars_written = 0
    provider_errors = 0

    for (market, prov_symbol) in sorted(supported_groups.keys()):
        group_items = supported_groups[(market, prov_symbol)]
        symbols_processed += 1
        last_closed = last_closed_trading_date(market, effective_now)
        raw_symbol = group_items[0][1].symbol
        asset = resolve_or_create_price_reference_asset(
            db,
            market=market,
            symbol=raw_symbol,
            provider_symbol=prov_symbol,
        )

        if market == "US" and finnhub_key_error is not None:
            provider_errors += 1
            repo.upsert_watermark(
                asset_id=asset.id,
                data_type=WATERMARK_DATA_TYPE,
                provider=PROVIDER_FINNHUB,
                last_error=finnhub_key_error,
            )

        windows = [
            win
            for head, current, _kinds in group_items
            if (
                win := compute_backfill_window(
                    market,
                    _as_utc(head.occurred_at),
                    _as_utc(current.cooldown_until),
                    last_closed,
                )
            )
            is not None
        ]

        split_events: tuple[SplitEventData, ...] = ()
        split_status = SPLIT_STATUS_NOT_APPLICABLE if market == "CRYPTO" else SPLIT_STATUS_OK
        providers = US_DPE_PROVIDERS if market == "US" else (PROVIDER_BINANCE,)
        adjustment_mode = ADJUSTMENT_SPLIT_ADJ if market == "US" else ADJUSTMENT_RAW

        group_bars: list[BarInput] = []
        if windows:
            group_start = min(w[0] for w in windows)
            group_end = max(w[1] for w in windows)
            expected_set = expected_daily_sessions(market, group_start, group_end) or set()

            existing_rows = (
                db.query(PriceBarDaily)
                .filter(
                    PriceBarDaily.asset_id == asset.id,
                    PriceBarDaily.provider.in_(providers),
                    PriceBarDaily.adjustment_mode == adjustment_mode,
                    PriceBarDaily.trading_date >= group_start,
                    PriceBarDaily.trading_date <= group_end,
                )
                .all()
            )
            existing_dates = {row.trading_date for row in existing_rows}
            missing_dates = sorted(day for day in expected_set if day not in existing_dates)

            if market == "US":
                min_occ_ny_date = min(
                    _as_utc(head.occurred_at).astimezone(NY_TZ).date()
                    for head, _cur, _k in group_items
                )
                split_query_start = min(group_start, min_occ_ny_date)
                split_query_end = max(group_end, effective_now.astimezone(NY_TZ).date())

                if missing_dates:
                    outcome = fetch_us_daily_bars(
                        prov_symbol,
                        missing_dates[0],
                        missing_dates[-1],
                        finnhub_api_key=finnhub_api_key,
                        split_start_date=split_query_start,
                        split_end_date=split_query_end,
                        client=http_client,
                        circuit_breaker=breaker,
                        now=effective_now,
                    )
                    if outcome.finnhub_result is not None:
                        if outcome.finnhub_result.status == FetchStatus.OK:
                            bars_written += _persist_missing_bars(
                                repo,
                                asset_id=asset.id,
                                provider=PROVIDER_FINNHUB,
                                adjustment_mode=ADJUSTMENT_SPLIT_ADJ,
                                currency=outcome.finnhub_result.currency,
                                bars=outcome.finnhub_result.bars,
                                existing_dates=existing_dates,
                                received_at=effective_now,
                            )
                        else:
                            provider_errors += 1
                            repo.upsert_watermark(
                                asset_id=asset.id,
                                data_type=WATERMARK_DATA_TYPE,
                                provider=PROVIDER_FINNHUB,
                                last_error=_format_fetch_error(outcome.finnhub_result),
                            )

                    if outcome.bars_result.provider == PROVIDER_YAHOO:
                        if outcome.bars_result.status == FetchStatus.OK:
                            bars_written += _persist_missing_bars(
                                repo,
                                asset_id=asset.id,
                                provider=PROVIDER_YAHOO,
                                adjustment_mode=ADJUSTMENT_SPLIT_ADJ,
                                currency=outcome.bars_result.currency,
                                bars=outcome.bars_result.bars,
                                existing_dates=existing_dates,
                                received_at=effective_now,
                            )
                        else:
                            provider_errors += 1
                            repo.upsert_watermark(
                                asset_id=asset.id,
                                data_type=WATERMARK_DATA_TYPE,
                                provider=PROVIDER_YAHOO,
                                last_error=_format_fetch_error(outcome.bars_result),
                            )
                    elif outcome.split_status != SPLIT_STATUS_OK and outcome.yahoo_result is not None:
                        provider_errors += 1
                        repo.upsert_watermark(
                            asset_id=asset.id,
                            data_type=WATERMARK_DATA_TYPE,
                            provider=PROVIDER_YAHOO,
                            last_error=_format_fetch_error(outcome.yahoo_result),
                        )
                    elif outcome.split_status == SPLIT_STATUS_OK:
                        _clear_stale_watermark_error(
                            repo,
                            asset_id=asset.id,
                            provider=PROVIDER_YAHOO,
                        )

                    split_events = outcome.split_events
                    split_status = outcome.split_status
                else:
                    split_events, split_status, yahoo_split_res = fetch_yahoo_split_events(
                        prov_symbol,
                        split_query_start,
                        split_query_end,
                        client=http_client,
                        now=effective_now,
                    )
                    if split_status != SPLIT_STATUS_OK:
                        provider_errors += 1
                        repo.upsert_watermark(
                            asset_id=asset.id,
                            data_type=WATERMARK_DATA_TYPE,
                            provider=PROVIDER_YAHOO,
                            last_error=_format_fetch_error(yahoo_split_res),
                        )
                    else:
                        _clear_stale_watermark_error(
                            repo,
                            asset_id=asset.id,
                            provider=PROVIDER_YAHOO,
                        )
            else:
                # CRYPTO -> Binance public klines
                if missing_dates:
                    binance_res = fetch_binance_daily_bars(
                        prov_symbol,
                        missing_dates[0],
                        missing_dates[-1],
                        client=http_client,
                        now=effective_now,
                    )
                    if binance_res.status == FetchStatus.OK:
                        bars_written += _persist_missing_bars(
                            repo,
                            asset_id=asset.id,
                            provider=PROVIDER_BINANCE,
                            adjustment_mode=ADJUSTMENT_RAW,
                            currency=binance_res.currency,
                            bars=binance_res.bars,
                            existing_dates=existing_dates,
                            received_at=effective_now,
                        )
                    else:
                        provider_errors += 1
                        repo.upsert_watermark(
                            asset_id=asset.id,
                            data_type=WATERMARK_DATA_TYPE,
                            provider=PROVIDER_BINANCE,
                            last_error=_format_fetch_error(binance_res),
                        )

            persisted_rows = (
                db.query(PriceBarDaily)
                .filter(
                    PriceBarDaily.asset_id == asset.id,
                    PriceBarDaily.provider.in_(providers),
                    PriceBarDaily.adjustment_mode == adjustment_mode,
                    PriceBarDaily.trading_date >= group_start,
                    PriceBarDaily.trading_date <= group_end,
                )
                .order_by(PriceBarDaily.trading_date.asc(), PriceBarDaily.id.asc())
                .all()
            )
            group_bars = [BarInput.from_daily_bar(row) for row in persisted_rows]
        elif market == "US":
            # No closed bars yet, still mark split status safely if no fetch occurred
            split_status = SPLIT_STATUS_OK

        watermark_last_success = _latest_watermark_success(
            db,
            asset_id=asset.id,
            providers=providers,
        )

        for head, current, pending_kinds in group_items:
            impulses_evaluated += 1
            evaluations_written += _evaluate_impulse_kinds(
                db,
                head=head,
                current=current,
                pending_kinds=pending_kinds,
                bars=group_bars,
                last_closed=last_closed,
                split_events=split_events,
                split_status=split_status,
                watermark_last_success_at=watermark_last_success,
                job_run_public_id=job_run.public_id,
            )

    for head, current, pending_kinds in unsupported_items:
        impulses_evaluated += 1
        evaluations_written += _evaluate_impulse_kinds(
            db,
            head=head,
            current=current,
            pending_kinds=pending_kinds,
            bars=[],
            last_closed=None,
            split_events=(),
            split_status=SPLIT_STATUS_FETCH_FAILED,
            watermark_last_success_at=None,
            job_run_public_id=job_run.public_id,
        )

    db.flush()
    return {
        "handler": DAILY_BACKFILL_JOB_KEY,
        "symbols_processed": symbols_processed,
        "impulses_evaluated": impulses_evaluated,
        "evaluations_written": evaluations_written,
        "bars_written": bars_written,
        "provider_errors": provider_errors,
    }


def build_decision_price_job_handlers(db: Session):
    return {
        DAILY_BACKFILL_JOB_KEY: lambda job_run: run_daily_backfill_job(db, job_run),
    }
