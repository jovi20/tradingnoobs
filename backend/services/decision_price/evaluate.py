"""Pure evaluation algorithms for PJ-006 decision price evidence.

Implements:
- ``touch.v1`` (``evaluate_touch`` / ``evaluate_better_price``)
- ``outcome.v1`` (``evaluate_outcome`` for 7d and 30d post-impulse outcomes)

Fail-closed invariants:
- ``NOT_TOUCHED`` is only emitted when the entire expected session window is
  closed, every expected session has a bar, quote currencies match exactly
  (never converting USD <-> USDT 1:1), and US split status is confirmed with
  zero splits in ``(occurred_at_date, latest_bar_received_at_date]``.
- ``UP`` / ``DOWN`` / ``FLAT`` follow the exact same comparability rules.
- Otherwise the evaluation yields ``UNKNOWN`` with an explicit ``reason_code``.
"""
from __future__ import annotations

from collections.abc import Sequence
from dataclasses import dataclass
from datetime import date, datetime, time, timedelta, timezone
from decimal import Decimal
import hashlib
import json
from typing import Any, Literal
from zoneinfo import ZoneInfo

from services.decision_price.clients import (
    DailyBarData,
    SPLIT_STATUS_NOT_APPLICABLE,
    SPLIT_STATUS_OK,
    SplitEventData,
)
from services.market_session_calendar import expected_daily_sessions


ALGORITHM_TOUCH = "touch.v1"
ALGORITHM_OUTCOME = "outcome.v1"

KIND_BETTER_PRICE = "BETTER_PRICE"
KIND_OUTCOME_7D = "OUTCOME_7D"
KIND_OUTCOME_30D = "OUTCOME_30D"

RESULT_TOUCHED = "TOUCHED"
RESULT_NOT_TOUCHED = "NOT_TOUCHED"
RESULT_UP = "UP"
RESULT_DOWN = "DOWN"
RESULT_FLAT = "FLAT"
RESULT_UNKNOWN = "UNKNOWN"

TERMINAL_RESULTS = frozenset(
    {RESULT_TOUCHED, RESULT_NOT_TOUCHED, RESULT_UP, RESULT_DOWN, RESULT_FLAT}
)

REASON_NONE = ""
REASON_INCOMPLETE = "INCOMPLETE"
REASON_UNIT_MISMATCH = "UNIT_MISMATCH"
REASON_SPLIT_IN_WINDOW = "SPLIT_IN_WINDOW"
REASON_SPLIT_STATUS_UNKNOWN = "SPLIT_STATUS_UNKNOWN"
REASON_UNSUPPORTED_MARKET = "UNSUPPORTED_MARKET"
REASON_NO_REFERENCE = "NO_REFERENCE"

FLAT_THRESHOLD = Decimal("0.005")
SUPPORTED_MARKETS = frozenset({"US", "CRYPTO"})
US_REGULAR_CLOSE_TIME = time(16, 0)
NY_TZ = ZoneInfo("America/New_York")

TouchDirection = Literal["BELOW", "ABOVE"]
OutcomeHorizon = Literal[7, 30]


@dataclass(frozen=True)
class BarInput:
    """Minimal immutable bar representation used by pure evaluation functions."""

    provider: str
    trading_date: date
    high_price: Decimal
    low_price: Decimal
    close_price: Decimal
    currency: str | None
    adjustment_mode: str
    received_at: datetime

    @classmethod
    def from_daily_bar(cls, bar: DailyBarData | Any) -> BarInput:
        if isinstance(bar, BarInput):
            return bar
        return cls(
            provider=str(bar.provider).lower(),
            trading_date=bar.trading_date,
            high_price=_to_decimal(bar.high_price),
            low_price=_to_decimal(bar.low_price),
            close_price=_to_decimal(bar.close_price),
            currency=str(bar.currency).strip().upper() if bar.currency else None,
            adjustment_mode=str(bar.adjustment_mode).strip().upper(),
            received_at=_as_utc(bar.received_at),
        )

    def to_snapshot_dict(self) -> dict[str, Any]:
        return {
            "provider": self.provider,
            "trading_date": self.trading_date.isoformat(),
            "high": _decimal_str(self.high_price),
            "low": _decimal_str(self.low_price),
            "close": _decimal_str(self.close_price),
            "currency": self.currency,
            "adjustment_mode": self.adjustment_mode,
            "received_at": _utc_iso(self.received_at),
        }


@dataclass(frozen=True)
class PriceEvaluationResult:
    kind: str
    result: str
    reason_code: str
    algorithm: str
    impulse_version_no: int
    evaluation_snapshot: dict[str, Any]
    inputs_hash: str
    window_end: date | None = None

    @property
    def is_terminal(self) -> bool:
        return is_terminal_result(self.result)


def _as_utc(value: datetime) -> datetime:
    if value.tzinfo is None:
        return value.replace(tzinfo=timezone.utc)
    return value.astimezone(timezone.utc)


def _utc_iso(value: datetime) -> str:
    return _as_utc(value).isoformat().replace("+00:00", "Z")


def _to_decimal(value: Decimal | int | float | str) -> Decimal:
    return value if isinstance(value, Decimal) else Decimal(str(value))


def _decimal_str(value: Decimal) -> str:
    if value == 0:
        return "0"
    return format(value.normalize(), "f")


def _market_date(market: str, dt: datetime) -> date:
    utc_dt = _as_utc(dt)
    if market == "US":
        return utc_dt.astimezone(NY_TZ).date()
    return utc_dt.date()


def _is_session(market: str, day: date) -> bool:
    sessions = expected_daily_sessions(market, day, day)
    return bool(sessions and day in sessions)


def is_terminal_result(result: str) -> bool:
    return result in TERMINAL_RESULTS


def should_stop_reevaluating(
    window_end: date | None,
    as_of_date: date,
    *,
    grace_days: int = 10,
) -> bool:
    if window_end is None:
        return False
    return as_of_date > window_end + timedelta(days=grace_days)


def direction_for_intended_action(intended_action: str) -> TouchDirection | None:
    normalized = str(intended_action or "").strip().upper()
    if normalized in ("BUY", "ADD"):
        return "BELOW"
    if normalized in ("SELL", "REDUCE", "SHORT"):
        return "ABOVE"
    return None


def last_closed_trading_date(market: str, now: datetime) -> date | None:
    """Return the latest closed trading session date for ``market`` at ``now``."""
    normalized = str(market or "").strip().upper()
    utc_now = _as_utc(now)

    if normalized == "CRYPTO":
        return utc_now.date() - timedelta(days=1)

    if normalized == "US":
        ny_now = utc_now.astimezone(NY_TZ)
        candidate = ny_now.date()
        if _is_session("US", candidate) and ny_now.time() >= US_REGULAR_CLOSE_TIME:
            return candidate
        candidate -= timedelta(days=1)
        for _ in range(14):
            if _is_session("US", candidate):
                return candidate
            candidate -= timedelta(days=1)
        return None

    return None


def next_trading_date_after(market: str, occurred_at: datetime) -> date | None:
    """Return ``d0``: the first trading session strictly after ``occurred_at``'s market date."""
    normalized = str(market or "").strip().upper()
    if normalized not in SUPPORTED_MARKETS:
        return None
    base_date = _market_date(normalized, occurred_at)
    candidate = base_date + timedelta(days=1)
    if normalized == "CRYPTO":
        return candidate
    for _ in range(14):
        if _is_session("US", candidate):
            return candidate
        candidate += timedelta(days=1)
    return None


def previous_trading_date(market: str, reference_date: date) -> date | None:
    """Return the latest trading session strictly before ``reference_date``."""
    normalized = str(market or "").strip().upper()
    if normalized not in SUPPORTED_MARKETS:
        return None
    candidate = reference_date - timedelta(days=1)
    if normalized == "CRYPTO":
        return candidate
    for _ in range(14):
        if _is_session("US", candidate):
            return candidate
        candidate -= timedelta(days=1)
    return None


def nth_trading_date_after(market: str, reference_dt: datetime, n: int) -> date | None:
    """Return the ``n``-th trading session strictly after ``reference_dt``'s market date."""
    if n < 1:
        raise ValueError("n must be >= 1")
    normalized = str(market or "").strip().upper()
    if normalized not in SUPPORTED_MARKETS:
        return None
    base_date = _market_date(normalized, reference_dt)
    if normalized == "CRYPTO":
        return base_date + timedelta(days=n)
    found = 0
    candidate = base_date
    for _ in range(n * 4 + 14):
        candidate += timedelta(days=1)
        if _is_session("US", candidate):
            found += 1
            if found == n:
                return candidate
    return None


def better_price_window_end(market: str, cooldown_until: datetime) -> date | None:
    """Return ``d1`` for ``BETTER_PRICE``: 5th trading day after ``cooldown_until``."""
    return nth_trading_date_after(market, cooldown_until, 5)


def outcome_target_date(
    market: str,
    occurred_at: datetime,
    horizon_days: OutcomeHorizon,
) -> date | None:
    """Return the last trading session on or before ``occurred_at_market_date + N`` calendar days."""
    if horizon_days not in (7, 30):
        raise ValueError("horizon_days must be 7 or 30")
    normalized = str(market or "").strip().upper()
    if normalized not in SUPPORTED_MARKETS:
        return None
    cutoff = _market_date(normalized, occurred_at) + timedelta(days=horizon_days)
    if normalized == "CRYPTO":
        return cutoff
    candidate = cutoff
    for _ in range(14):
        if _is_session("US", candidate):
            return candidate
        candidate -= timedelta(days=1)
    return None


def compute_backfill_window(
    market: str,
    occurred_at: datetime,
    cooldown_until: datetime,
    last_closed_date: date | None,
) -> tuple[date, date] | None:
    """Return ``(start_date, end_date)`` of closed daily bars needed for an impulse."""
    normalized = str(market or "").strip().upper()
    if normalized not in SUPPORTED_MARKETS or last_closed_date is None:
        return None
    d0 = next_trading_date_after(normalized, occurred_at)
    d1 = better_price_window_end(normalized, cooldown_until)
    if d0 is None or d1 is None:
        return None
    prev_before_d0 = previous_trading_date(normalized, d0)
    if prev_before_d0 is None:
        return None
    occ_date = _market_date(normalized, occurred_at)
    # Include the trading day prior to occurred_at's trading day so prev_before_d0
    # and the pre-impulse session are always covered.
    start_date = previous_trading_date(normalized, prev_before_d0) or prev_before_d0
    thirty_five_day_cap = occ_date + timedelta(days=35)
    end_date = min(last_closed_date, max(thirty_five_day_cap, d1))
    if start_date > end_date:
        return None
    return start_date, end_date


def compute_inputs_hash(inputs_payload: dict[str, Any]) -> str:
    """Compute a deterministic 64-char SHA-256 hex digest over evaluation inputs."""
    canonical = json.dumps(
        inputs_payload,
        sort_keys=True,
        separators=(",", ":"),
        ensure_ascii=False,
    )
    return hashlib.sha256(canonical.encode("utf-8")).hexdigest()


def _normalize_bars_by_date(
    bars: Sequence[BarInput | DailyBarData | Any],
) -> dict[date, BarInput]:
    selected: dict[date, BarInput] = {}
    for raw_bar in bars:
        bar = BarInput.from_daily_bar(raw_bar)
        existing = selected.get(bar.trading_date)
        if existing is None or (bar.received_at, bar.provider) >= (
            existing.received_at,
            existing.provider,
        ):
            selected[bar.trading_date] = bar
    return selected


def _normalize_splits(split_events: Sequence[SplitEventData]) -> list[SplitEventData]:
    return sorted(
        split_events,
        key=lambda item: (item.ex_date, item.ratio, item.provider),
    )


def _split_snapshot_list(split_events: Sequence[SplitEventData]) -> list[dict[str, Any]]:
    return [
        {
            "ex_date": s.ex_date.isoformat(),
            "numerator": _decimal_str(s.numerator),
            "denominator": _decimal_str(s.denominator),
            "ratio": s.ratio,
            "provider": s.provider,
        }
        for s in split_events
    ]


def _has_split_in_comparability_window(
    *,
    market: str,
    occurred_at: datetime,
    used_bars: Sequence[BarInput],
    last_closed_date: date | None,
    split_events: Sequence[SplitEventData],
) -> bool:
    if market != "US" or not split_events:
        return False
    occ_date = _market_date("US", occurred_at)
    if used_bars:
        upper_date = max(_market_date("US", bar.received_at) for bar in used_bars)
    elif last_closed_date is not None:
        upper_date = last_closed_date
    else:
        return False
    return any(occ_date < split.ex_date <= upper_date for split in split_events)


def evaluate_touch(
    *,
    market: str,
    reference_price: Decimal | None,
    reference_currency: str | None,
    direction: TouchDirection,
    occurred_at: datetime,
    window_start: date | None,
    window_end: date | None,
    bars: Sequence[BarInput | DailyBarData | Any],
    last_closed_date: date | None,
    split_events: Sequence[SplitEventData] = (),
    split_status: str = SPLIT_STATUS_OK,
    impulse_version_no: int = 1,
    kind: str = KIND_BETTER_PRICE,
    watermark_last_success_at: datetime | None = None,
) -> PriceEvaluationResult:
    """Evaluate whether ``reference_price`` was touched in ``[window_start, window_end]``.

    Algorithm: ``touch.v1``.
    """
    if direction not in ("BELOW", "ABOVE"):
        raise ValueError(f"Unsupported touch direction: {direction!r}")

    normalized_market = str(market or "").strip().upper()
    normalized_currency = (
        str(reference_currency).strip().upper()
        if reference_currency is not None and str(reference_currency).strip()
        else None
    )
    normalized_price = _to_decimal(reference_price) if reference_price is not None else None
    normalized_split_status = (
        SPLIT_STATUS_NOT_APPLICABLE
        if normalized_market == "CRYPTO"
        else str(split_status or "").strip().upper()
    )
    sorted_splits = _normalize_splits(split_events) if normalized_market == "US" else []

    expected_set: set[date] | None = None
    if (
        normalized_market in SUPPORTED_MARKETS
        and window_start is not None
        and window_end is not None
    ):
        if window_start > window_end:
            raise ValueError("window_start cannot be after window_end")
        expected_set = expected_daily_sessions(normalized_market, window_start, window_end)

    expected_sessions = sorted(expected_set) if expected_set is not None else []
    bars_by_date = _normalize_bars_by_date(bars)

    used_bars: list[BarInput] = []
    if expected_set is not None and last_closed_date is not None:
        for session_date in expected_sessions:
            if session_date <= last_closed_date and session_date in bars_by_date:
                used_bars.append(bars_by_date[session_date])

    used_dates = {bar.trading_date for bar in used_bars}
    missing_sessions = [day for day in expected_sessions if day not in used_dates]
    window_closed = bool(
        expected_set is not None
        and window_end is not None
        and last_closed_date is not None
        and window_end <= last_closed_date
    )

    touched_date: date | None = None
    touched_provider: str | None = None

    if normalized_market not in SUPPORTED_MARKETS or expected_set is None:
        result = RESULT_UNKNOWN
        reason_code = REASON_UNSUPPORTED_MARKET
    elif normalized_price is None or normalized_price <= 0 or normalized_currency is None:
        result = RESULT_UNKNOWN
        reason_code = REASON_NO_REFERENCE
    elif normalized_market == "US" and normalized_split_status != SPLIT_STATUS_OK:
        result = RESULT_UNKNOWN
        reason_code = REASON_SPLIT_STATUS_UNKNOWN
    elif _has_split_in_comparability_window(
        market=normalized_market,
        occurred_at=occurred_at,
        used_bars=used_bars,
        last_closed_date=last_closed_date,
        split_events=sorted_splits,
    ):
        result = RESULT_UNKNOWN
        reason_code = REASON_SPLIT_IN_WINDOW
    elif any(bar.currency != normalized_currency for bar in used_bars):
        result = RESULT_UNKNOWN
        reason_code = REASON_UNIT_MISMATCH
    else:
        for bar in used_bars:
            if (direction == "BELOW" and bar.low_price <= normalized_price) or (
                direction == "ABOVE" and bar.high_price >= normalized_price
            ):
                touched_date = bar.trading_date
                touched_provider = bar.provider
                break

        if touched_date is not None:
            result = RESULT_TOUCHED
            reason_code = REASON_NONE
        elif window_closed and expected_sessions and not missing_sessions:
            result = RESULT_NOT_TOUCHED
            reason_code = REASON_NONE
        else:
            result = RESULT_UNKNOWN
            reason_code = REASON_INCOMPLETE

    inputs_payload: dict[str, Any] = {
        "algorithm": ALGORITHM_TOUCH,
        "kind": kind,
        "impulse_version_no": impulse_version_no,
        "market": normalized_market,
        "P": _decimal_str(normalized_price) if normalized_price is not None else None,
        "u": normalized_currency,
        "dir": direction,
        "d0": window_start.isoformat() if window_start is not None else None,
        "d1": window_end.isoformat() if window_end is not None else None,
        "window_closed": window_closed,
        "expected_sessions": [day.isoformat() for day in expected_sessions],
        "used_bars": [bar.to_snapshot_dict() for bar in used_bars],
        "split_events": _split_snapshot_list(sorted_splits),
        "split_status": normalized_split_status,
    }
    inputs_hash = compute_inputs_hash(inputs_payload)

    snapshot: dict[str, Any] = {
        **inputs_payload,
        "last_closed_date": last_closed_date.isoformat() if last_closed_date is not None else None,
        "result": result,
        "reason_code": reason_code,
        "touched_date": touched_date.isoformat() if touched_date is not None else None,
        "touched_provider": touched_provider,
        "missing_sessions": [day.isoformat() for day in missing_sessions],
        "missing_count": len(missing_sessions),
        "watermark_last_success_at": (
            _utc_iso(watermark_last_success_at)
            if watermark_last_success_at is not None
            else None
        ),
    }

    return PriceEvaluationResult(
        kind=kind,
        result=result,
        reason_code=reason_code,
        algorithm=ALGORITHM_TOUCH,
        impulse_version_no=impulse_version_no,
        evaluation_snapshot=snapshot,
        inputs_hash=inputs_hash,
        window_end=window_end,
    )


def evaluate_better_price(
    *,
    market: str,
    intended_action: str,
    seen_price: Decimal | None,
    seen_price_currency: str | None,
    occurred_at: datetime,
    cooldown_until: datetime,
    bars: Sequence[BarInput | DailyBarData | Any],
    last_closed_date: date | None,
    split_events: Sequence[SplitEventData] = (),
    split_status: str = SPLIT_STATUS_OK,
    impulse_version_no: int = 1,
    watermark_last_success_at: datetime | None = None,
) -> PriceEvaluationResult | None:
    """Evaluate ``BETTER_PRICE`` for an impulse, returning ``None`` for ``OTHER`` action."""
    direction = direction_for_intended_action(intended_action)
    if direction is None:
        return None
    normalized_market = str(market or "").strip().upper()
    d0 = next_trading_date_after(normalized_market, occurred_at)
    d1 = better_price_window_end(normalized_market, cooldown_until)
    return evaluate_touch(
        market=normalized_market,
        reference_price=seen_price,
        reference_currency=seen_price_currency,
        direction=direction,
        occurred_at=occurred_at,
        window_start=d0,
        window_end=d1,
        bars=bars,
        last_closed_date=last_closed_date,
        split_events=split_events,
        split_status=split_status,
        impulse_version_no=impulse_version_no,
        kind=KIND_BETTER_PRICE,
        watermark_last_success_at=watermark_last_success_at,
    )


def evaluate_outcome(
    *,
    market: str,
    horizon_days: OutcomeHorizon,
    seen_price: Decimal | None,
    seen_price_currency: str | None,
    occurred_at: datetime,
    bars: Sequence[BarInput | DailyBarData | Any],
    last_closed_date: date | None,
    split_events: Sequence[SplitEventData] = (),
    split_status: str = SPLIT_STATUS_OK,
    impulse_version_no: int = 1,
    watermark_last_success_at: datetime | None = None,
) -> PriceEvaluationResult:
    """Evaluate 7d or 30d post-impulse outcome (``UP`` / ``DOWN`` / ``FLAT`` / ``UNKNOWN``).

    Algorithm: ``outcome.v1``.
    """
    if horizon_days not in (7, 30):
        raise ValueError("horizon_days must be 7 or 30")

    kind = KIND_OUTCOME_7D if horizon_days == 7 else KIND_OUTCOME_30D
    normalized_market = str(market or "").strip().upper()
    normalized_seen_price = _to_decimal(seen_price) if seen_price is not None else None
    normalized_seen_ccy = (
        str(seen_price_currency).strip().upper()
        if seen_price_currency is not None and str(seen_price_currency).strip()
        else None
    )
    normalized_split_status = (
        SPLIT_STATUS_NOT_APPLICABLE
        if normalized_market == "CRYPTO"
        else str(split_status or "").strip().upper()
    )
    sorted_splits = _normalize_splits(split_events) if normalized_market == "US" else []

    d0 = next_trading_date_after(normalized_market, occurred_at)
    prev_date = previous_trading_date(normalized_market, d0) if d0 is not None else None
    target_date = outcome_target_date(normalized_market, occurred_at, horizon_days)
    bars_by_date = _normalize_bars_by_date(bars)

    target_bar: BarInput | None = None
    if (
        target_date is not None
        and last_closed_date is not None
        and target_date <= last_closed_date
    ):
        target_bar = bars_by_date.get(target_date)

    prev_bar: BarInput | None = None
    if (
        prev_date is not None
        and last_closed_date is not None
        and prev_date <= last_closed_date
    ):
        prev_bar = bars_by_date.get(prev_date)

    window_closed = bool(
        target_date is not None
        and last_closed_date is not None
        and target_date <= last_closed_date
    )

    used_bars: list[BarInput] = []
    expected_dates: list[date] = []
    ref_price: Decimal | None = None
    ref_currency: str | None = None
    ref_source: str | None = None

    if normalized_market in SUPPORTED_MARKETS and target_date is not None:
        if normalized_seen_price is not None:
            expected_dates = [target_date]
            if target_bar is not None:
                used_bars = [target_bar]
            ref_price = normalized_seen_price
            ref_currency = normalized_seen_ccy
            ref_source = "SEEN_PRICE"
        else:
            expected_dates = [d for d in (prev_date, target_date) if d is not None]
            if prev_bar is not None:
                used_bars.append(prev_bar)
            if target_bar is not None and (prev_bar is None or target_bar.trading_date != prev_bar.trading_date):
                used_bars.append(target_bar)
            if prev_bar is not None:
                ref_price = prev_bar.close_price
                ref_currency = prev_bar.currency
                ref_source = "PREV_CLOSE"

    used_dates = {bar.trading_date for bar in used_bars}
    missing_sessions = [day for day in expected_dates if day not in used_dates]

    target_close: Decimal | None = target_bar.close_price if target_bar is not None else None
    change_pct: Decimal | None = None

    if normalized_market not in SUPPORTED_MARKETS or target_date is None:
        result = RESULT_UNKNOWN
        reason_code = REASON_UNSUPPORTED_MARKET
    elif normalized_market == "US" and normalized_split_status != SPLIT_STATUS_OK:
        result = RESULT_UNKNOWN
        reason_code = REASON_SPLIT_STATUS_UNKNOWN
    elif _has_split_in_comparability_window(
        market=normalized_market,
        occurred_at=occurred_at,
        used_bars=used_bars,
        last_closed_date=last_closed_date,
        split_events=sorted_splits,
    ):
        result = RESULT_UNKNOWN
        reason_code = REASON_SPLIT_IN_WINDOW
    elif normalized_seen_price is not None and (
        normalized_seen_price <= 0 or normalized_seen_ccy is None
    ):
        result = RESULT_UNKNOWN
        reason_code = REASON_NO_REFERENCE
    elif not window_closed or target_bar is None:
        result = RESULT_UNKNOWN
        reason_code = REASON_INCOMPLETE
    elif normalized_seen_price is None and prev_bar is None:
        result = RESULT_UNKNOWN
        reason_code = REASON_INCOMPLETE
    elif ref_price is None or ref_price <= 0:
        result = RESULT_UNKNOWN
        reason_code = REASON_NO_REFERENCE
    elif ref_currency is None or target_bar.currency != ref_currency:
        result = RESULT_UNKNOWN
        reason_code = REASON_UNIT_MISMATCH
    else:
        change_ratio = (target_bar.close_price - ref_price) / ref_price
        change_pct = (change_ratio * Decimal("100")).quantize(Decimal("0.0001"))
        if abs(change_ratio) <= FLAT_THRESHOLD:
            result = RESULT_FLAT
        elif change_ratio > FLAT_THRESHOLD:
            result = RESULT_UP
        else:
            result = RESULT_DOWN
        reason_code = REASON_NONE

    inputs_payload: dict[str, Any] = {
        "algorithm": ALGORITHM_OUTCOME,
        "kind": kind,
        "horizon_days": horizon_days,
        "impulse_version_no": impulse_version_no,
        "market": normalized_market,
        "P": _decimal_str(ref_price) if ref_price is not None else None,
        "u": ref_currency,
        "reference_source": ref_source,
        "d0": d0.isoformat() if d0 is not None else None,
        "prev_trading_date": prev_date.isoformat() if prev_date is not None else None,
        "target_date": target_date.isoformat() if target_date is not None else None,
        "window_closed": window_closed,
        "expected_sessions": [day.isoformat() for day in expected_dates],
        "used_bars": [bar.to_snapshot_dict() for bar in used_bars],
        "split_events": _split_snapshot_list(sorted_splits),
        "split_status": normalized_split_status,
    }
    inputs_hash = compute_inputs_hash(inputs_payload)

    snapshot: dict[str, Any] = {
        **inputs_payload,
        "last_closed_date": last_closed_date.isoformat() if last_closed_date is not None else None,
        "result": result,
        "reason_code": reason_code,
        "target_close": _decimal_str(target_close) if target_close is not None else None,
        "change_pct": _decimal_str(change_pct) if change_pct is not None else None,
        "missing_sessions": [day.isoformat() for day in missing_sessions],
        "missing_count": len(missing_sessions),
        "watermark_last_success_at": (
            _utc_iso(watermark_last_success_at)
            if watermark_last_success_at is not None
            else None
        ),
    }

    return PriceEvaluationResult(
        kind=kind,
        result=result,
        reason_code=reason_code,
        algorithm=ALGORITHM_OUTCOME,
        impulse_version_no=impulse_version_no,
        evaluation_snapshot=snapshot,
        inputs_hash=inputs_hash,
        window_end=target_date,
    )
