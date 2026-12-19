"""Pure-HTTPX daily bar and split-event clients for decision price evidence.

Sources:
- US equities: Finnhub ``/stock/candle`` (with same-NY-day 401/403 circuit
  breaker) and Yahoo Finance v8 chart REST fallback (with ``events=split``).
- Crypto: Binance public ``GET /api/v3/klines`` (``interval=1d``, strictly
  aligned to UTC 00:00, USDT-quoted, explicit errors without swallowing).

This module deliberately avoids importing ``services.providers``, ``yfinance``,
``akshare``, ``pandas``, ``market_data_service``, or ``market_data_orchestrator``.
"""
from __future__ import annotations

from dataclasses import dataclass
from datetime import date, datetime, time, timedelta, timezone
from decimal import Decimal, InvalidOperation
from enum import Enum
import math
import re
import threading
from typing import Any
from urllib.parse import quote
from zoneinfo import ZoneInfo, ZoneInfoNotFoundError

import httpx


PROVIDER_FINNHUB = "dpe_finnhub"
PROVIDER_YAHOO = "dpe_yahoo"
PROVIDER_BINANCE = "dpe_binance"

ADJUSTMENT_SPLIT_ADJ = "SPLIT_ADJ"
ADJUSTMENT_RAW = "RAW"

SPLIT_STATUS_OK = "OK"
SPLIT_STATUS_FETCH_FAILED = "FETCH_FAILED"
SPLIT_STATUS_NOT_SUPPORTED = "NOT_SUPPORTED"
SPLIT_STATUS_NOT_APPLICABLE = "NOT_APPLICABLE"

FINNHUB_CANDLE_URL = "https://finnhub.io/api/v1/stock/candle"
YAHOO_CHART_URL_TEMPLATE = "https://query1.finance.yahoo.com/v8/finance/chart/{symbol}"
BINANCE_KLINES_URL = "https://api.binance.com/api/v3/klines"

DEFAULT_TIMEOUT_SECONDS = 10.0
MAX_CALENDAR_DAYS_PER_REQUEST = 40
MS_PER_DAY = 86_400_000
SECONDS_PER_DAY = 86_400

NY_TZ = ZoneInfo("America/New_York")

_US_SYMBOL_RE = re.compile(r"^[A-Z0-9][A-Z0-9.\-]{0,19}$")
_CRYPTO_SYMBOL_RE = re.compile(r"^[A-Z0-9]{2,20}$")


class FetchStatus(str, Enum):
    OK = "OK"
    EMPTY = "EMPTY"
    HTTP_ERROR = "HTTP_ERROR"
    PARSE_ERROR = "PARSE_ERROR"


@dataclass(frozen=True)
class DailyBarData:
    trading_date: date
    open_price: Decimal
    high_price: Decimal
    low_price: Decimal
    close_price: Decimal
    currency: str
    adjustment_mode: str
    provider: str
    received_at: datetime
    adjusted_close: Decimal | None = None
    volume: Decimal | None = None
    raw_payload: dict[str, Any] | None = None

    def to_repository_row(self) -> dict[str, Any]:
        return {
            "trading_date": self.trading_date,
            "open_price": self.open_price,
            "high_price": self.high_price,
            "low_price": self.low_price,
            "close_price": self.close_price,
            "adjusted_close": self.adjusted_close,
            "volume": self.volume,
            "currency": self.currency,
            "adjustment_mode": self.adjustment_mode,
            "received_at": self.received_at,
            "quality_status": "GOOD",
            "raw_payload": self.raw_payload,
        }


@dataclass(frozen=True)
class SplitEventData:
    ex_date: date
    numerator: Decimal
    denominator: Decimal
    ratio: str
    provider: str
    raw_timestamp: int | None = None


@dataclass(frozen=True)
class DailyBarsFetchResult:
    provider: str
    symbol: str
    status: FetchStatus
    bars: tuple[DailyBarData, ...] = ()
    currency: str | None = None
    adjustment_mode: str | None = None
    http_status: int | None = None
    error_code: str | None = None
    error_message: str | None = None
    received_at: datetime | None = None
    split_events: tuple[SplitEventData, ...] = ()
    split_status: str | None = None


@dataclass(frozen=True)
class UsMarketFetchOutcome:
    bars_result: DailyBarsFetchResult
    finnhub_result: DailyBarsFetchResult | None
    yahoo_result: DailyBarsFetchResult | None
    split_events: tuple[SplitEventData, ...]
    split_status: str


class FinnhubCircuitBreaker:
    """Trips for the rest of the New York trading day on Finnhub 401/403."""

    def __init__(self) -> None:
        self._lock = threading.Lock()
        self._tripped_ny_date: date | None = None
        self._tripped_http_status: int | None = None

    def is_open(self, now: datetime | None = None) -> bool:
        current_ny_date = _as_utc(now or _utc_now()).astimezone(NY_TZ).date()
        with self._lock:
            return self._tripped_ny_date == current_ny_date

    def tripped_status(self, now: datetime | None = None) -> int | None:
        current_ny_date = _as_utc(now or _utc_now()).astimezone(NY_TZ).date()
        with self._lock:
            if self._tripped_ny_date == current_ny_date:
                return self._tripped_http_status
            return None

    def trip(self, *, http_status: int, now: datetime | None = None) -> None:
        current_ny_date = _as_utc(now or _utc_now()).astimezone(NY_TZ).date()
        with self._lock:
            self._tripped_ny_date = current_ny_date
            self._tripped_http_status = http_status

    def reset(self) -> None:
        with self._lock:
            self._tripped_ny_date = None
            self._tripped_http_status = None


_default_finnhub_circuit_breaker = FinnhubCircuitBreaker()


def get_default_finnhub_circuit_breaker() -> FinnhubCircuitBreaker:
    return _default_finnhub_circuit_breaker


def _utc_now() -> datetime:
    return datetime.now(timezone.utc)


def _as_utc(value: datetime) -> datetime:
    if value.tzinfo is None:
        return value.replace(tzinfo=timezone.utc)
    return value.astimezone(timezone.utc)


def _date_chunks(start_date: date, end_date: date, *, max_days: int = MAX_CALENDAR_DAYS_PER_REQUEST) -> list[tuple[date, date]]:
    if start_date > end_date:
        raise ValueError("start_date cannot be after end_date")
    chunks: list[tuple[date, date]] = []
    cursor = start_date
    while cursor <= end_date:
        chunk_end = min(end_date, cursor + timedelta(days=max_days - 1))
        chunks.append((cursor, chunk_end))
        cursor = chunk_end + timedelta(days=1)
    return chunks


def normalize_us_symbol(symbol: str) -> str:
    cleaned = str(symbol or "").strip().upper()
    if not _US_SYMBOL_RE.fullmatch(cleaned) or ".." in cleaned:
        raise ValueError(f"Invalid US symbol: {symbol!r}")
    return cleaned


def _to_yahoo_us_symbol(symbol: str) -> str:
    return normalize_us_symbol(symbol).replace(".", "-")


def normalize_binance_symbol(symbol: str) -> str:
    raw = str(symbol or "").strip().upper()
    if not raw:
        raise ValueError("Crypto symbol is required")

    if "/" in raw or "-" in raw:
        parts = re.split(r"[/\-]", raw)
        if len(parts) != 2 or not parts[0] or not parts[1]:
            raise ValueError(f"Invalid crypto symbol: {symbol!r}")
        base, quote_ccy = parts[0], parts[1]
        if quote_ccy in ("USDT", "USD"):
            normalized = f"{base}USDT"
        else:
            raise ValueError(f"Unsupported Binance quote currency in symbol: {symbol!r}")
    else:
        normalized = raw if raw.endswith("USDT") and len(raw) > 4 else f"{raw}USDT"

    if not _CRYPTO_SYMBOL_RE.fullmatch(normalized):
        raise ValueError(f"Invalid Binance symbol: {symbol!r}")
    return normalized


def _parse_positive_decimal(value: Any, field: str) -> Decimal:
    if isinstance(value, bool) or value is None or value == "":
        raise ValueError(f"{field} is missing")
    try:
        dec = value if isinstance(value, Decimal) else Decimal(str(value))
    except (InvalidOperation, ValueError, TypeError) as exc:
        raise ValueError(f"{field} is not a valid decimal") from exc
    if not dec.is_finite() or dec <= 0:
        raise ValueError(f"{field} must be finite and positive")
    return dec


def _parse_optional_nonneg_decimal(value: Any, field: str) -> Decimal | None:
    if value is None or value == "":
        return None
    if isinstance(value, bool):
        raise ValueError(f"{field} must be numeric")
    try:
        dec = value if isinstance(value, Decimal) else Decimal(str(value))
    except (InvalidOperation, ValueError, TypeError) as exc:
        raise ValueError(f"{field} is not a valid decimal") from exc
    if not dec.is_finite() or dec < 0:
        raise ValueError(f"{field} must be finite and non-negative")
    return dec


def _parse_unix_int(value: Any, field: str) -> int:
    if isinstance(value, bool) or not isinstance(value, (int, float)):
        raise ValueError(f"{field} must be numeric")
    if isinstance(value, float) and (not math.isfinite(value) or not value.is_integer()):
        raise ValueError(f"{field} must be an integer timestamp")
    return int(value)


def _validate_ohlc(open_p: Decimal, high_p: Decimal, low_p: Decimal, close_p: Decimal) -> None:
    del open_p, close_p
    if high_p < low_p:
        raise ValueError("high_price cannot be less than low_price")


def _yahoo_timestamp_to_date(timestamp_sec: int, exchange_tz: ZoneInfo) -> date:
    if timestamp_sec % SECONDS_PER_DAY == 0:
        return datetime.fromtimestamp(timestamp_sec, tz=timezone.utc).date()
    return datetime.fromtimestamp(timestamp_sec, tz=timezone.utc).astimezone(exchange_tz).date()


def _resolve_zoneinfo(name: Any, fallback: ZoneInfo = NY_TZ) -> ZoneInfo:
    if isinstance(name, str) and name.strip():
        try:
            return ZoneInfo(name.strip())
        except ZoneInfoNotFoundError:
            return fallback
    return fallback


def _get_response(
    *,
    url: str,
    params: dict[str, Any],
    headers: dict[str, str],
    client: httpx.Client | None,
    timeout: float,
) -> httpx.Response:
    if client is not None:
        return client.get(url, params=params, headers=headers)
    with httpx.Client(timeout=timeout, follow_redirects=False) as own_client:
        return own_client.get(url, params=params, headers=headers)


def _fetch_finnhub_chunk(
    *,
    normalized_symbol: str,
    start_date: date,
    end_date: date,
    api_key: str,
    client: httpx.Client | None,
    circuit_breaker: FinnhubCircuitBreaker,
    received_at: datetime,
    timeout: float,
) -> DailyBarsFetchResult:
    if circuit_breaker.is_open(received_at):
        tripped_status = circuit_breaker.tripped_status(received_at)
        return DailyBarsFetchResult(
            provider=PROVIDER_FINNHUB,
            symbol=normalized_symbol,
            status=FetchStatus.HTTP_ERROR,
            currency="USD",
            adjustment_mode=ADJUSTMENT_SPLIT_ADJ,
            http_status=tripped_status,
            error_code="FINNHUB_CIRCUIT_OPEN",
            error_message="Finnhub circuit breaker open for current New York trading day",
            received_at=received_at,
            split_status=SPLIT_STATUS_NOT_SUPPORTED,
        )

    from_ts = int(datetime.combine(start_date, time.min, tzinfo=timezone.utc).timestamp())
    to_ts = int(
        (datetime.combine(end_date, time.min, tzinfo=timezone.utc) + timedelta(days=1)).timestamp()
    ) - 1

    try:
        response = _get_response(
            url=FINNHUB_CANDLE_URL,
            params={
                "symbol": normalized_symbol,
                "resolution": "D",
                "from": from_ts,
                "to": to_ts,
            },
            headers={
                "X-Finnhub-Token": api_key,
                "Accept": "application/json",
            },
            client=client,
            timeout=timeout,
        )
    except httpx.HTTPError as exc:
        return DailyBarsFetchResult(
            provider=PROVIDER_FINNHUB,
            symbol=normalized_symbol,
            status=FetchStatus.HTTP_ERROR,
            currency="USD",
            adjustment_mode=ADJUSTMENT_SPLIT_ADJ,
            error_code=f"FINNHUB_NETWORK_{type(exc).__name__}",
            error_message=f"Finnhub network failure ({type(exc).__name__})",
            received_at=received_at,
            split_status=SPLIT_STATUS_NOT_SUPPORTED,
        )

    if response.status_code in (401, 403):
        circuit_breaker.trip(http_status=response.status_code, now=received_at)
        return DailyBarsFetchResult(
            provider=PROVIDER_FINNHUB,
            symbol=normalized_symbol,
            status=FetchStatus.HTTP_ERROR,
            currency="USD",
            adjustment_mode=ADJUSTMENT_SPLIT_ADJ,
            http_status=response.status_code,
            error_code=f"FINNHUB_HTTP_{response.status_code}",
            error_message=f"Finnhub rejected request with HTTP {response.status_code}",
            received_at=received_at,
            split_status=SPLIT_STATUS_NOT_SUPPORTED,
        )

    if response.status_code != 200:
        return DailyBarsFetchResult(
            provider=PROVIDER_FINNHUB,
            symbol=normalized_symbol,
            status=FetchStatus.HTTP_ERROR,
            currency="USD",
            adjustment_mode=ADJUSTMENT_SPLIT_ADJ,
            http_status=response.status_code,
            error_code=f"FINNHUB_HTTP_{response.status_code}",
            error_message=f"Finnhub returned HTTP {response.status_code}",
            received_at=received_at,
            split_status=SPLIT_STATUS_NOT_SUPPORTED,
        )

    try:
        payload = response.json()
    except ValueError:
        return DailyBarsFetchResult(
            provider=PROVIDER_FINNHUB,
            symbol=normalized_symbol,
            status=FetchStatus.PARSE_ERROR,
            currency="USD",
            adjustment_mode=ADJUSTMENT_SPLIT_ADJ,
            http_status=response.status_code,
            error_code="FINNHUB_INVALID_JSON",
            error_message="Finnhub returned malformed JSON",
            received_at=received_at,
            split_status=SPLIT_STATUS_NOT_SUPPORTED,
        )

    if not isinstance(payload, dict):
        return DailyBarsFetchResult(
            provider=PROVIDER_FINNHUB,
            symbol=normalized_symbol,
            status=FetchStatus.PARSE_ERROR,
            currency="USD",
            adjustment_mode=ADJUSTMENT_SPLIT_ADJ,
            http_status=response.status_code,
            error_code="FINNHUB_INVALID_PAYLOAD",
            error_message="Finnhub payload is not a JSON object",
            received_at=received_at,
            split_status=SPLIT_STATUS_NOT_SUPPORTED,
        )

    status_flag = payload.get("s")
    if status_flag == "no_data":
        return DailyBarsFetchResult(
            provider=PROVIDER_FINNHUB,
            symbol=normalized_symbol,
            status=FetchStatus.EMPTY,
            currency="USD",
            adjustment_mode=ADJUSTMENT_SPLIT_ADJ,
            http_status=response.status_code,
            error_code="FINNHUB_NO_DATA",
            error_message="Finnhub returned no_data",
            received_at=received_at,
            split_status=SPLIT_STATUS_NOT_SUPPORTED,
        )

    if status_flag != "ok":
        return DailyBarsFetchResult(
            provider=PROVIDER_FINNHUB,
            symbol=normalized_symbol,
            status=FetchStatus.PARSE_ERROR,
            currency="USD",
            adjustment_mode=ADJUSTMENT_SPLIT_ADJ,
            http_status=response.status_code,
            error_code="FINNHUB_UNEXPECTED_STATUS",
            error_message=f"Finnhub payload status was {status_flag!r}",
            received_at=received_at,
            split_status=SPLIT_STATUS_NOT_SUPPORTED,
        )

    timestamps = payload.get("t")
    opens = payload.get("o")
    highs = payload.get("h")
    lows = payload.get("l")
    closes = payload.get("c")
    volumes = payload.get("v")

    if not all(isinstance(series, list) for series in (timestamps, opens, highs, lows, closes)):
        return DailyBarsFetchResult(
            provider=PROVIDER_FINNHUB,
            symbol=normalized_symbol,
            status=FetchStatus.PARSE_ERROR,
            currency="USD",
            adjustment_mode=ADJUSTMENT_SPLIT_ADJ,
            http_status=response.status_code,
            error_code="FINNHUB_MISSING_SERIES",
            error_message="Finnhub candle arrays are missing or malformed",
            received_at=received_at,
            split_status=SPLIT_STATUS_NOT_SUPPORTED,
        )

    count = len(timestamps)
    if not all(len(series) == count for series in (opens, highs, lows, closes)):
        return DailyBarsFetchResult(
            provider=PROVIDER_FINNHUB,
            symbol=normalized_symbol,
            status=FetchStatus.PARSE_ERROR,
            currency="USD",
            adjustment_mode=ADJUSTMENT_SPLIT_ADJ,
            http_status=response.status_code,
            error_code="FINNHUB_LENGTH_MISMATCH",
            error_message="Finnhub candle arrays have mismatched lengths",
            received_at=received_at,
            split_status=SPLIT_STATUS_NOT_SUPPORTED,
        )

    if volumes is not None and (not isinstance(volumes, list) or len(volumes) != count):
        return DailyBarsFetchResult(
            provider=PROVIDER_FINNHUB,
            symbol=normalized_symbol,
            status=FetchStatus.PARSE_ERROR,
            currency="USD",
            adjustment_mode=ADJUSTMENT_SPLIT_ADJ,
            http_status=response.status_code,
            error_code="FINNHUB_VOLUME_MISMATCH",
            error_message="Finnhub volume array length mismatches candle timestamps",
            received_at=received_at,
            split_status=SPLIT_STATUS_NOT_SUPPORTED,
        )

    if count == 0:
        return DailyBarsFetchResult(
            provider=PROVIDER_FINNHUB,
            symbol=normalized_symbol,
            status=FetchStatus.EMPTY,
            currency="USD",
            adjustment_mode=ADJUSTMENT_SPLIT_ADJ,
            http_status=response.status_code,
            error_code="FINNHUB_EMPTY_BARS",
            error_message="Finnhub returned zero daily bars",
            received_at=received_at,
            split_status=SPLIT_STATUS_NOT_SUPPORTED,
        )

    bars_by_date: dict[date, DailyBarData] = {}
    try:
        for idx in range(count):
            ts = _parse_unix_int(timestamps[idx], "t")
            trading_date = datetime.fromtimestamp(ts, tz=timezone.utc).date()
            open_p = _parse_positive_decimal(opens[idx], "o")
            high_p = _parse_positive_decimal(highs[idx], "h")
            low_p = _parse_positive_decimal(lows[idx], "l")
            close_p = _parse_positive_decimal(closes[idx], "c")
            _validate_ohlc(open_p, high_p, low_p, close_p)
            vol = (
                _parse_optional_nonneg_decimal(volumes[idx], "v")
                if volumes is not None
                else None
            )
            if start_date <= trading_date <= end_date:
                bars_by_date[trading_date] = DailyBarData(
                    trading_date=trading_date,
                    open_price=open_p,
                    high_price=high_p,
                    low_price=low_p,
                    close_price=close_p,
                    volume=vol,
                    currency="USD",
                    adjustment_mode=ADJUSTMENT_SPLIT_ADJ,
                    provider=PROVIDER_FINNHUB,
                    received_at=received_at,
                    raw_payload={
                        "t": ts,
                        "o": opens[idx],
                        "h": highs[idx],
                        "l": lows[idx],
                        "c": closes[idx],
                        "v": volumes[idx] if volumes is not None else None,
                    },
                )
    except ValueError as exc:
        return DailyBarsFetchResult(
            provider=PROVIDER_FINNHUB,
            symbol=normalized_symbol,
            status=FetchStatus.PARSE_ERROR,
            currency="USD",
            adjustment_mode=ADJUSTMENT_SPLIT_ADJ,
            http_status=response.status_code,
            error_code="FINNHUB_INVALID_BAR",
            error_message=f"Invalid Finnhub bar value: {exc}",
            received_at=received_at,
            split_status=SPLIT_STATUS_NOT_SUPPORTED,
        )

    ordered_bars = tuple(bars_by_date[day] for day in sorted(bars_by_date))
    if not ordered_bars:
        return DailyBarsFetchResult(
            provider=PROVIDER_FINNHUB,
            symbol=normalized_symbol,
            status=FetchStatus.EMPTY,
            currency="USD",
            adjustment_mode=ADJUSTMENT_SPLIT_ADJ,
            http_status=response.status_code,
            error_code="FINNHUB_NO_BARS_IN_RANGE",
            error_message="Finnhub returned no bars in requested date window",
            received_at=received_at,
            split_status=SPLIT_STATUS_NOT_SUPPORTED,
        )

    return DailyBarsFetchResult(
        provider=PROVIDER_FINNHUB,
        symbol=normalized_symbol,
        status=FetchStatus.OK,
        bars=ordered_bars,
        currency="USD",
        adjustment_mode=ADJUSTMENT_SPLIT_ADJ,
        http_status=response.status_code,
        received_at=received_at,
        split_status=SPLIT_STATUS_NOT_SUPPORTED,
    )


def fetch_finnhub_daily_bars(
    symbol: str,
    start_date: date,
    end_date: date,
    *,
    api_key: str,
    client: httpx.Client | None = None,
    circuit_breaker: FinnhubCircuitBreaker | None = None,
    now: datetime | None = None,
    timeout: float = DEFAULT_TIMEOUT_SECONDS,
) -> DailyBarsFetchResult:
    """Fetch split-adjusted US daily bars from Finnhub ``/stock/candle``."""
    received_at = _as_utc(now or _utc_now())
    normalized_symbol = normalize_us_symbol(symbol)
    if not api_key or not api_key.strip():
        return DailyBarsFetchResult(
            provider=PROVIDER_FINNHUB,
            symbol=normalized_symbol,
            status=FetchStatus.HTTP_ERROR,
            currency="USD",
            adjustment_mode=ADJUSTMENT_SPLIT_ADJ,
            error_code="FINNHUB_MISSING_API_KEY",
            error_message="Finnhub API key is not configured",
            received_at=received_at,
            split_status=SPLIT_STATUS_NOT_SUPPORTED,
        )

    breaker = circuit_breaker or _default_finnhub_circuit_breaker
    chunks = _date_chunks(start_date, end_date)
    merged: dict[date, DailyBarData] = {}
    last_http_status: int | None = None

    for chunk_start, chunk_end in chunks:
        chunk_result = _fetch_finnhub_chunk(
            normalized_symbol=normalized_symbol,
            start_date=chunk_start,
            end_date=chunk_end,
            api_key=api_key.strip(),
            client=client,
            circuit_breaker=breaker,
            received_at=received_at,
            timeout=timeout,
        )
        last_http_status = chunk_result.http_status
        if chunk_result.status in (FetchStatus.HTTP_ERROR, FetchStatus.PARSE_ERROR):
            return chunk_result
        for bar in chunk_result.bars:
            merged[bar.trading_date] = bar

    ordered = tuple(merged[day] for day in sorted(merged))
    if not ordered:
        return DailyBarsFetchResult(
            provider=PROVIDER_FINNHUB,
            symbol=normalized_symbol,
            status=FetchStatus.EMPTY,
            currency="USD",
            adjustment_mode=ADJUSTMENT_SPLIT_ADJ,
            http_status=last_http_status,
            error_code="FINNHUB_NO_DATA",
            error_message="Finnhub returned no bars for requested range",
            received_at=received_at,
            split_status=SPLIT_STATUS_NOT_SUPPORTED,
        )

    return DailyBarsFetchResult(
        provider=PROVIDER_FINNHUB,
        symbol=normalized_symbol,
        status=FetchStatus.OK,
        bars=ordered,
        currency="USD",
        adjustment_mode=ADJUSTMENT_SPLIT_ADJ,
        http_status=last_http_status,
        received_at=received_at,
        split_status=SPLIT_STATUS_NOT_SUPPORTED,
    )


def _parse_yahoo_splits(
    result_obj: dict[str, Any],
    exchange_tz: ZoneInfo,
) -> tuple[SplitEventData, ...]:
    events = result_obj.get("events")
    if events is None:
        return ()
    if not isinstance(events, dict):
        raise ValueError("events must be an object")
    splits_raw = events.get("splits")
    if splits_raw is None:
        return ()
    if not isinstance(splits_raw, dict):
        raise ValueError("events.splits must be an object")

    parsed: list[SplitEventData] = []
    for entry in splits_raw.values():
        if not isinstance(entry, dict):
            raise ValueError("split event entry must be an object")
        ts = _parse_unix_int(entry.get("date"), "split.date")
        numerator = _parse_positive_decimal(entry.get("numerator"), "split.numerator")
        denominator = _parse_positive_decimal(entry.get("denominator"), "split.denominator")
        ex_date = _yahoo_timestamp_to_date(ts, exchange_tz)
        raw_ratio = entry.get("splitRatio")
        ratio = (
            str(raw_ratio).strip()
            if isinstance(raw_ratio, str) and raw_ratio.strip()
            else f"{numerator}:{denominator}"
        )
        parsed.append(
            SplitEventData(
                ex_date=ex_date,
                numerator=numerator,
                denominator=denominator,
                ratio=ratio,
                provider=PROVIDER_YAHOO,
                raw_timestamp=ts,
            )
        )
    parsed.sort(key=lambda item: (item.ex_date, item.raw_timestamp or 0, item.ratio))
    return tuple(parsed)


def _fetch_yahoo_chunk(
    *,
    normalized_symbol: str,
    yahoo_symbol: str,
    query_start: date,
    query_end: date,
    bar_start: date,
    bar_end: date,
    client: httpx.Client | None,
    received_at: datetime,
    timeout: float,
) -> DailyBarsFetchResult:
    period1 = int(datetime.combine(query_start, time.min, tzinfo=timezone.utc).timestamp())
    period2 = int(
        (datetime.combine(query_end, time.min, tzinfo=timezone.utc) + timedelta(days=1)).timestamp()
    )
    url = YAHOO_CHART_URL_TEMPLATE.format(symbol=quote(yahoo_symbol, safe="-"))

    try:
        response = _get_response(
            url=url,
            params={
                "interval": "1d",
                "period1": period1,
                "period2": period2,
                "events": "split",
            },
            headers={
                "User-Agent": "Mozilla/5.0 (compatible; TradingNoobsDecisionPrice/1.0)",
                "Accept": "application/json",
            },
            client=client,
            timeout=timeout,
        )
    except httpx.HTTPError as exc:
        return DailyBarsFetchResult(
            provider=PROVIDER_YAHOO,
            symbol=normalized_symbol,
            status=FetchStatus.HTTP_ERROR,
            adjustment_mode=ADJUSTMENT_SPLIT_ADJ,
            error_code=f"YAHOO_NETWORK_{type(exc).__name__}",
            error_message=f"Yahoo chart network failure ({type(exc).__name__})",
            received_at=received_at,
            split_status=SPLIT_STATUS_FETCH_FAILED,
        )

    if response.status_code != 200:
        return DailyBarsFetchResult(
            provider=PROVIDER_YAHOO,
            symbol=normalized_symbol,
            status=FetchStatus.HTTP_ERROR,
            adjustment_mode=ADJUSTMENT_SPLIT_ADJ,
            http_status=response.status_code,
            error_code=f"YAHOO_HTTP_{response.status_code}",
            error_message=f"Yahoo chart returned HTTP {response.status_code}",
            received_at=received_at,
            split_status=SPLIT_STATUS_FETCH_FAILED,
        )

    try:
        payload = response.json()
    except ValueError:
        return DailyBarsFetchResult(
            provider=PROVIDER_YAHOO,
            symbol=normalized_symbol,
            status=FetchStatus.PARSE_ERROR,
            adjustment_mode=ADJUSTMENT_SPLIT_ADJ,
            http_status=response.status_code,
            error_code="YAHOO_INVALID_JSON",
            error_message="Yahoo chart returned malformed JSON",
            received_at=received_at,
            split_status=SPLIT_STATUS_FETCH_FAILED,
        )

    if not isinstance(payload, dict) or not isinstance(payload.get("chart"), dict):
        return DailyBarsFetchResult(
            provider=PROVIDER_YAHOO,
            symbol=normalized_symbol,
            status=FetchStatus.PARSE_ERROR,
            adjustment_mode=ADJUSTMENT_SPLIT_ADJ,
            http_status=response.status_code,
            error_code="YAHOO_INVALID_PAYLOAD",
            error_message="Yahoo chart payload missing chart envelope",
            received_at=received_at,
            split_status=SPLIT_STATUS_FETCH_FAILED,
        )

    chart = payload["chart"]
    if chart.get("error") is not None:
        return DailyBarsFetchResult(
            provider=PROVIDER_YAHOO,
            symbol=normalized_symbol,
            status=FetchStatus.HTTP_ERROR,
            adjustment_mode=ADJUSTMENT_SPLIT_ADJ,
            http_status=response.status_code,
            error_code="YAHOO_CHART_ERROR",
            error_message="Yahoo chart returned an error object",
            received_at=received_at,
            split_status=SPLIT_STATUS_FETCH_FAILED,
        )

    results = chart.get("result")
    if not isinstance(results, list) or not results or not isinstance(results[0], dict):
        return DailyBarsFetchResult(
            provider=PROVIDER_YAHOO,
            symbol=normalized_symbol,
            status=FetchStatus.EMPTY,
            adjustment_mode=ADJUSTMENT_SPLIT_ADJ,
            http_status=response.status_code,
            error_code="YAHOO_EMPTY_RESULT",
            error_message="Yahoo chart returned no result entries",
            received_at=received_at,
            split_status=SPLIT_STATUS_FETCH_FAILED,
        )

    result_obj = results[0]
    meta = result_obj.get("meta")
    if not isinstance(meta, dict):
        return DailyBarsFetchResult(
            provider=PROVIDER_YAHOO,
            symbol=normalized_symbol,
            status=FetchStatus.PARSE_ERROR,
            adjustment_mode=ADJUSTMENT_SPLIT_ADJ,
            http_status=response.status_code,
            error_code="YAHOO_MISSING_META",
            error_message="Yahoo chart response missing meta object",
            received_at=received_at,
            split_status=SPLIT_STATUS_FETCH_FAILED,
        )

    raw_currency = meta.get("currency")
    if not isinstance(raw_currency, str) or not raw_currency.strip():
        return DailyBarsFetchResult(
            provider=PROVIDER_YAHOO,
            symbol=normalized_symbol,
            status=FetchStatus.PARSE_ERROR,
            adjustment_mode=ADJUSTMENT_SPLIT_ADJ,
            http_status=response.status_code,
            error_code="YAHOO_MISSING_CURRENCY",
            error_message="Yahoo chart meta missing currency",
            received_at=received_at,
            split_status=SPLIT_STATUS_FETCH_FAILED,
        )
    currency = raw_currency.strip().upper()
    exchange_tz = _resolve_zoneinfo(meta.get("exchangeTimezoneName"), fallback=NY_TZ)

    try:
        split_events = _parse_yahoo_splits(result_obj, exchange_tz)
    except ValueError as exc:
        return DailyBarsFetchResult(
            provider=PROVIDER_YAHOO,
            symbol=normalized_symbol,
            status=FetchStatus.PARSE_ERROR,
            currency=currency,
            adjustment_mode=ADJUSTMENT_SPLIT_ADJ,
            http_status=response.status_code,
            error_code="YAHOO_INVALID_SPLITS",
            error_message=f"Invalid Yahoo split payload: {exc}",
            received_at=received_at,
            split_status=SPLIT_STATUS_FETCH_FAILED,
        )

    timestamps = result_obj.get("timestamp")
    if timestamps is None or timestamps == []:
        return DailyBarsFetchResult(
            provider=PROVIDER_YAHOO,
            symbol=normalized_symbol,
            status=FetchStatus.EMPTY,
            currency=currency,
            adjustment_mode=ADJUSTMENT_SPLIT_ADJ,
            http_status=response.status_code,
            error_code="YAHOO_EMPTY_BARS",
            error_message="Yahoo chart returned zero timestamps",
            received_at=received_at,
            split_events=split_events,
            split_status=SPLIT_STATUS_OK,
        )

    if not isinstance(timestamps, list):
        return DailyBarsFetchResult(
            provider=PROVIDER_YAHOO,
            symbol=normalized_symbol,
            status=FetchStatus.PARSE_ERROR,
            currency=currency,
            adjustment_mode=ADJUSTMENT_SPLIT_ADJ,
            http_status=response.status_code,
            error_code="YAHOO_INVALID_TIMESTAMPS",
            error_message="Yahoo chart timestamps field is not a list",
            received_at=received_at,
            split_events=split_events,
            split_status=SPLIT_STATUS_OK,
        )

    indicators = result_obj.get("indicators")
    quote_list = indicators.get("quote") if isinstance(indicators, dict) else None
    quote_obj = (
        quote_list[0]
        if isinstance(quote_list, list) and quote_list and isinstance(quote_list[0], dict)
        else None
    )
    if quote_obj is None:
        return DailyBarsFetchResult(
            provider=PROVIDER_YAHOO,
            symbol=normalized_symbol,
            status=FetchStatus.PARSE_ERROR,
            currency=currency,
            adjustment_mode=ADJUSTMENT_SPLIT_ADJ,
            http_status=response.status_code,
            error_code="YAHOO_MISSING_QUOTE",
            error_message="Yahoo chart indicators.quote missing",
            received_at=received_at,
            split_events=split_events,
            split_status=SPLIT_STATUS_OK,
        )

    opens = quote_obj.get("open")
    highs = quote_obj.get("high")
    lows = quote_obj.get("low")
    closes = quote_obj.get("close")
    volumes = quote_obj.get("volume")

    adj_list = indicators.get("adjclose") if isinstance(indicators, dict) else None
    adjcloses = (
        adj_list[0].get("adjclose")
        if isinstance(adj_list, list) and adj_list and isinstance(adj_list[0], dict)
        else None
    )

    count = len(timestamps)
    if not all(
        isinstance(series, list) and len(series) == count
        for series in (opens, highs, lows, closes)
    ):
        return DailyBarsFetchResult(
            provider=PROVIDER_YAHOO,
            symbol=normalized_symbol,
            status=FetchStatus.PARSE_ERROR,
            currency=currency,
            adjustment_mode=ADJUSTMENT_SPLIT_ADJ,
            http_status=response.status_code,
            error_code="YAHOO_SERIES_MISMATCH",
            error_message="Yahoo chart OHLC arrays missing or length mismatched",
            received_at=received_at,
            split_events=split_events,
            split_status=SPLIT_STATUS_OK,
        )

    if volumes is not None and (not isinstance(volumes, list) or len(volumes) != count):
        return DailyBarsFetchResult(
            provider=PROVIDER_YAHOO,
            symbol=normalized_symbol,
            status=FetchStatus.PARSE_ERROR,
            currency=currency,
            adjustment_mode=ADJUSTMENT_SPLIT_ADJ,
            http_status=response.status_code,
            error_code="YAHOO_VOLUME_MISMATCH",
            error_message="Yahoo chart volume array length mismatched",
            received_at=received_at,
            split_events=split_events,
            split_status=SPLIT_STATUS_OK,
        )

    if adjcloses is not None and (not isinstance(adjcloses, list) or len(adjcloses) != count):
        return DailyBarsFetchResult(
            provider=PROVIDER_YAHOO,
            symbol=normalized_symbol,
            status=FetchStatus.PARSE_ERROR,
            currency=currency,
            adjustment_mode=ADJUSTMENT_SPLIT_ADJ,
            http_status=response.status_code,
            error_code="YAHOO_ADJCLOSE_MISMATCH",
            error_message="Yahoo chart adjclose array length mismatched",
            received_at=received_at,
            split_events=split_events,
            split_status=SPLIT_STATUS_OK,
        )

    bars_by_date: dict[date, DailyBarData] = {}
    try:
        for idx in range(count):
            ts = _parse_unix_int(timestamps[idx], "timestamp")
            raw_o, raw_h, raw_l, raw_c = opens[idx], highs[idx], lows[idx], closes[idx]
            if raw_o is None and raw_h is None and raw_l is None and raw_c is None:
                continue
            open_p = _parse_positive_decimal(raw_o, "open")
            high_p = _parse_positive_decimal(raw_h, "high")
            low_p = _parse_positive_decimal(raw_l, "low")
            close_p = _parse_positive_decimal(raw_c, "close")
            _validate_ohlc(open_p, high_p, low_p, close_p)
            vol = (
                _parse_optional_nonneg_decimal(volumes[idx], "volume")
                if volumes is not None
                else None
            )
            adj_close = (
                _parse_positive_decimal(adjcloses[idx], "adjclose")
                if adjcloses is not None and adjcloses[idx] is not None
                else None
            )
            trading_date = _yahoo_timestamp_to_date(ts, exchange_tz)
            if bar_start <= trading_date <= bar_end:
                bars_by_date[trading_date] = DailyBarData(
                    trading_date=trading_date,
                    open_price=open_p,
                    high_price=high_p,
                    low_price=low_p,
                    close_price=close_p,
                    adjusted_close=adj_close,
                    volume=vol,
                    currency=currency,
                    adjustment_mode=ADJUSTMENT_SPLIT_ADJ,
                    provider=PROVIDER_YAHOO,
                    received_at=received_at,
                    raw_payload={
                        "t": ts,
                        "o": raw_o,
                        "h": raw_h,
                        "l": raw_l,
                        "c": raw_c,
                        "adjclose": adjcloses[idx] if adjcloses is not None else None,
                        "v": volumes[idx] if volumes is not None else None,
                    },
                )
    except ValueError as exc:
        return DailyBarsFetchResult(
            provider=PROVIDER_YAHOO,
            symbol=normalized_symbol,
            status=FetchStatus.PARSE_ERROR,
            currency=currency,
            adjustment_mode=ADJUSTMENT_SPLIT_ADJ,
            http_status=response.status_code,
            error_code="YAHOO_INVALID_BAR",
            error_message=f"Invalid Yahoo bar value: {exc}",
            received_at=received_at,
            split_events=split_events,
            split_status=SPLIT_STATUS_OK,
        )

    ordered = tuple(bars_by_date[day] for day in sorted(bars_by_date))
    if not ordered:
        return DailyBarsFetchResult(
            provider=PROVIDER_YAHOO,
            symbol=normalized_symbol,
            status=FetchStatus.EMPTY,
            currency=currency,
            adjustment_mode=ADJUSTMENT_SPLIT_ADJ,
            http_status=response.status_code,
            error_code="YAHOO_NO_BARS_IN_RANGE",
            error_message="Yahoo chart returned no bars in requested date window",
            received_at=received_at,
            split_events=split_events,
            split_status=SPLIT_STATUS_OK,
        )

    return DailyBarsFetchResult(
        provider=PROVIDER_YAHOO,
        symbol=normalized_symbol,
        status=FetchStatus.OK,
        bars=ordered,
        currency=currency,
        adjustment_mode=ADJUSTMENT_SPLIT_ADJ,
        http_status=response.status_code,
        received_at=received_at,
        split_events=split_events,
        split_status=SPLIT_STATUS_OK,
    )


def fetch_yahoo_daily_bars(
    symbol: str,
    start_date: date,
    end_date: date,
    *,
    split_start_date: date | None = None,
    split_end_date: date | None = None,
    client: httpx.Client | None = None,
    now: datetime | None = None,
    timeout: float = DEFAULT_TIMEOUT_SECONDS,
) -> DailyBarsFetchResult:
    """Fetch split-adjusted daily bars and split events from Yahoo Finance v8 chart."""
    received_at = _as_utc(now or _utc_now())
    normalized_symbol = normalize_us_symbol(symbol)
    yahoo_symbol = _to_yahoo_us_symbol(normalized_symbol)
    effective_query_start = (
        min(start_date, split_start_date) if split_start_date is not None else start_date
    )
    effective_query_end = (
        max(end_date, split_end_date) if split_end_date is not None else end_date
    )
    chunks = _date_chunks(effective_query_start, effective_query_end)

    merged_bars: dict[date, DailyBarData] = {}
    merged_splits: dict[tuple[date, str], SplitEventData] = {}
    detected_currency: str | None = None
    last_http_status: int | None = None

    for chunk_start, chunk_end in chunks:
        chunk_result = _fetch_yahoo_chunk(
            normalized_symbol=normalized_symbol,
            yahoo_symbol=yahoo_symbol,
            query_start=chunk_start,
            query_end=chunk_end,
            bar_start=start_date,
            bar_end=end_date,
            client=client,
            received_at=received_at,
            timeout=timeout,
        )
        last_http_status = chunk_result.http_status
        if chunk_result.currency:
            detected_currency = chunk_result.currency
        if chunk_result.status in (FetchStatus.HTTP_ERROR, FetchStatus.PARSE_ERROR):
            return chunk_result
        if chunk_result.split_status != SPLIT_STATUS_OK:
            return chunk_result
        for bar in chunk_result.bars:
            merged_bars[bar.trading_date] = bar
        for split in chunk_result.split_events:
            merged_splits[(split.ex_date, split.ratio)] = split

    ordered_bars = tuple(merged_bars[day] for day in sorted(merged_bars))
    ordered_splits = tuple(
        sorted(merged_splits.values(), key=lambda item: (item.ex_date, item.raw_timestamp or 0, item.ratio))
    )
    if not ordered_bars:
        return DailyBarsFetchResult(
            provider=PROVIDER_YAHOO,
            symbol=normalized_symbol,
            status=FetchStatus.EMPTY,
            currency=detected_currency,
            adjustment_mode=ADJUSTMENT_SPLIT_ADJ,
            http_status=last_http_status,
            error_code="YAHOO_EMPTY_BARS",
            error_message="Yahoo chart returned no bars for requested range",
            received_at=received_at,
            split_events=ordered_splits,
            split_status=SPLIT_STATUS_OK,
        )

    return DailyBarsFetchResult(
        provider=PROVIDER_YAHOO,
        symbol=normalized_symbol,
        status=FetchStatus.OK,
        bars=ordered_bars,
        currency=detected_currency,
        adjustment_mode=ADJUSTMENT_SPLIT_ADJ,
        http_status=last_http_status,
        received_at=received_at,
        split_events=ordered_splits,
        split_status=SPLIT_STATUS_OK,
    )


def fetch_yahoo_split_events(
    symbol: str,
    start_date: date,
    end_date: date,
    *,
    client: httpx.Client | None = None,
    now: datetime | None = None,
    timeout: float = DEFAULT_TIMEOUT_SECONDS,
) -> tuple[tuple[SplitEventData, ...], str, DailyBarsFetchResult]:
    """Fetch Yahoo split events for ``[start_date, end_date]`` without requiring bars."""
    result = fetch_yahoo_daily_bars(
        symbol,
        start_date,
        end_date,
        client=client,
        now=now,
        timeout=timeout,
    )
    if result.split_status == SPLIT_STATUS_OK:
        return result.split_events, SPLIT_STATUS_OK, result
    return (), SPLIT_STATUS_FETCH_FAILED, result


def fetch_us_daily_bars(
    symbol: str,
    start_date: date,
    end_date: date,
    *,
    finnhub_api_key: str | None = None,
    split_start_date: date | None = None,
    split_end_date: date | None = None,
    client: httpx.Client | None = None,
    circuit_breaker: FinnhubCircuitBreaker | None = None,
    now: datetime | None = None,
    timeout: float = DEFAULT_TIMEOUT_SECONDS,
) -> UsMarketFetchOutcome:
    """Fetch US daily bars (Finnhub primary when available, Yahoo fallback) and split events."""
    received_at = _as_utc(now or _utc_now())
    effective_split_start = (
        min(start_date, split_start_date)
        if split_start_date is not None
        else start_date
    )
    effective_split_end = (
        max(end_date, split_end_date)
        if split_end_date is not None
        else max(end_date, received_at.astimezone(NY_TZ).date())
    )
    breaker = circuit_breaker or _default_finnhub_circuit_breaker

    finnhub_result: DailyBarsFetchResult | None = None
    if finnhub_api_key and finnhub_api_key.strip() and not breaker.is_open(received_at):
        finnhub_result = fetch_finnhub_daily_bars(
            symbol,
            start_date,
            end_date,
            api_key=finnhub_api_key,
            client=client,
            circuit_breaker=breaker,
            now=received_at,
            timeout=timeout,
        )

    if finnhub_result is not None and finnhub_result.status == FetchStatus.OK:
        split_events, split_status, yahoo_split_result = fetch_yahoo_split_events(
            symbol,
            effective_split_start,
            effective_split_end,
            client=client,
            now=received_at,
            timeout=timeout,
        )
        return UsMarketFetchOutcome(
            bars_result=finnhub_result,
            finnhub_result=finnhub_result,
            yahoo_result=yahoo_split_result,
            split_events=split_events,
            split_status=split_status,
        )

    yahoo_result = fetch_yahoo_daily_bars(
        symbol,
        start_date,
        end_date,
        split_start_date=effective_split_start,
        split_end_date=effective_split_end,
        client=client,
        now=received_at,
        timeout=timeout,
    )
    split_status = (
        SPLIT_STATUS_OK
        if yahoo_result.split_status == SPLIT_STATUS_OK
        else SPLIT_STATUS_FETCH_FAILED
    )
    return UsMarketFetchOutcome(
        bars_result=yahoo_result,
        finnhub_result=finnhub_result,
        yahoo_result=yahoo_result,
        split_events=yahoo_result.split_events if split_status == SPLIT_STATUS_OK else (),
        split_status=split_status,
    )


def _fetch_binance_chunk(
    *,
    normalized_symbol: str,
    start_date: date,
    end_date: date,
    client: httpx.Client | None,
    received_at: datetime,
    timeout: float,
) -> DailyBarsFetchResult:
    start_ms = int(datetime.combine(start_date, time.min, tzinfo=timezone.utc).timestamp() * 1000)
    end_ms = (
        int(
            (datetime.combine(end_date, time.min, tzinfo=timezone.utc) + timedelta(days=1)).timestamp()
            * 1000
        )
        - 1
    )
    limit = min(max((end_date - start_date).days + 1, 1), 1000)

    try:
        response = _get_response(
            url=BINANCE_KLINES_URL,
            params={
                "symbol": normalized_symbol,
                "interval": "1d",
                "startTime": start_ms,
                "endTime": end_ms,
                "limit": limit,
            },
            headers={"Accept": "application/json"},
            client=client,
            timeout=timeout,
        )
    except httpx.HTTPError as exc:
        return DailyBarsFetchResult(
            provider=PROVIDER_BINANCE,
            symbol=normalized_symbol,
            status=FetchStatus.HTTP_ERROR,
            currency="USDT",
            adjustment_mode=ADJUSTMENT_RAW,
            error_code=f"BINANCE_NETWORK_{type(exc).__name__}",
            error_message=f"Binance network failure ({type(exc).__name__})",
            received_at=received_at,
            split_status=SPLIT_STATUS_NOT_APPLICABLE,
        )

    if response.status_code != 200:
        binance_code: int | None = None
        try:
            body = response.json()
            if isinstance(body, dict) and isinstance(body.get("code"), int):
                binance_code = body["code"]
        except ValueError:
            binance_code = None
        suffix = f" (code {binance_code})" if binance_code is not None else ""
        return DailyBarsFetchResult(
            provider=PROVIDER_BINANCE,
            symbol=normalized_symbol,
            status=FetchStatus.HTTP_ERROR,
            currency="USDT",
            adjustment_mode=ADJUSTMENT_RAW,
            http_status=response.status_code,
            error_code=f"BINANCE_HTTP_{response.status_code}",
            error_message=f"Binance returned HTTP {response.status_code}{suffix}",
            received_at=received_at,
            split_status=SPLIT_STATUS_NOT_APPLICABLE,
        )

    try:
        payload = response.json()
    except ValueError:
        return DailyBarsFetchResult(
            provider=PROVIDER_BINANCE,
            symbol=normalized_symbol,
            status=FetchStatus.PARSE_ERROR,
            currency="USDT",
            adjustment_mode=ADJUSTMENT_RAW,
            http_status=response.status_code,
            error_code="BINANCE_INVALID_JSON",
            error_message="Binance returned malformed JSON",
            received_at=received_at,
            split_status=SPLIT_STATUS_NOT_APPLICABLE,
        )

    if not isinstance(payload, list):
        return DailyBarsFetchResult(
            provider=PROVIDER_BINANCE,
            symbol=normalized_symbol,
            status=FetchStatus.PARSE_ERROR,
            currency="USDT",
            adjustment_mode=ADJUSTMENT_RAW,
            http_status=response.status_code,
            error_code="BINANCE_INVALID_PAYLOAD",
            error_message="Binance klines response must be a JSON list",
            received_at=received_at,
            split_status=SPLIT_STATUS_NOT_APPLICABLE,
        )

    if len(payload) == 0:
        return DailyBarsFetchResult(
            provider=PROVIDER_BINANCE,
            symbol=normalized_symbol,
            status=FetchStatus.EMPTY,
            currency="USDT",
            adjustment_mode=ADJUSTMENT_RAW,
            http_status=response.status_code,
            error_code="BINANCE_EMPTY_BARS",
            error_message="Binance returned zero daily klines",
            received_at=received_at,
            split_status=SPLIT_STATUS_NOT_APPLICABLE,
        )

    bars_by_date: dict[date, DailyBarData] = {}
    try:
        for row in payload:
            if not isinstance(row, list) or len(row) < 7:
                raise ValueError("kline row must have at least 7 elements")
            open_time_ms = _parse_unix_int(row[0], "open_time_ms")
            close_time_ms = _parse_unix_int(row[6], "close_time_ms")
            if open_time_ms % MS_PER_DAY != 0:
                raise ValueError("kline open_time_ms is not aligned to UTC 00:00:00.000")
            trading_date = datetime.fromtimestamp(open_time_ms / 1000, tz=timezone.utc).date()
            open_p = _parse_positive_decimal(row[1], "open")
            high_p = _parse_positive_decimal(row[2], "high")
            low_p = _parse_positive_decimal(row[3], "low")
            close_p = _parse_positive_decimal(row[4], "close")
            _validate_ohlc(open_p, high_p, low_p, close_p)
            vol = _parse_optional_nonneg_decimal(row[5], "volume")
            if start_date <= trading_date <= end_date:
                bars_by_date[trading_date] = DailyBarData(
                    trading_date=trading_date,
                    open_price=open_p,
                    high_price=high_p,
                    low_price=low_p,
                    close_price=close_p,
                    volume=vol,
                    currency="USDT",
                    adjustment_mode=ADJUSTMENT_RAW,
                    provider=PROVIDER_BINANCE,
                    received_at=received_at,
                    raw_payload={
                        "open_time_ms": open_time_ms,
                        "close_time_ms": close_time_ms,
                        "o": str(row[1]),
                        "h": str(row[2]),
                        "l": str(row[3]),
                        "c": str(row[4]),
                        "v": str(row[5]),
                    },
                )
    except ValueError as exc:
        code = (
            "BINANCE_MISALIGNED_OPEN_TIME"
            if "aligned to UTC 00:00" in str(exc)
            else "BINANCE_INVALID_BAR"
        )
        return DailyBarsFetchResult(
            provider=PROVIDER_BINANCE,
            symbol=normalized_symbol,
            status=FetchStatus.PARSE_ERROR,
            currency="USDT",
            adjustment_mode=ADJUSTMENT_RAW,
            http_status=response.status_code,
            error_code=code,
            error_message=f"Invalid Binance kline: {exc}",
            received_at=received_at,
            split_status=SPLIT_STATUS_NOT_APPLICABLE,
        )

    ordered = tuple(bars_by_date[day] for day in sorted(bars_by_date))
    if not ordered:
        return DailyBarsFetchResult(
            provider=PROVIDER_BINANCE,
            symbol=normalized_symbol,
            status=FetchStatus.EMPTY,
            currency="USDT",
            adjustment_mode=ADJUSTMENT_RAW,
            http_status=response.status_code,
            error_code="BINANCE_NO_BARS_IN_RANGE",
            error_message="Binance returned no klines within requested UTC date window",
            received_at=received_at,
            split_status=SPLIT_STATUS_NOT_APPLICABLE,
        )

    return DailyBarsFetchResult(
        provider=PROVIDER_BINANCE,
        symbol=normalized_symbol,
        status=FetchStatus.OK,
        bars=ordered,
        currency="USDT",
        adjustment_mode=ADJUSTMENT_RAW,
        http_status=response.status_code,
        received_at=received_at,
        split_status=SPLIT_STATUS_NOT_APPLICABLE,
    )


def fetch_binance_daily_bars(
    symbol: str,
    start_date: date,
    end_date: date,
    *,
    client: httpx.Client | None = None,
    now: datetime | None = None,
    timeout: float = DEFAULT_TIMEOUT_SECONDS,
) -> DailyBarsFetchResult:
    """Fetch UTC-aligned USDT daily klines from Binance public REST API."""
    received_at = _as_utc(now or _utc_now())
    normalized_symbol = normalize_binance_symbol(symbol)
    chunks = _date_chunks(start_date, end_date)
    merged: dict[date, DailyBarData] = {}
    last_http_status: int | None = None

    for chunk_start, chunk_end in chunks:
        chunk_result = _fetch_binance_chunk(
            normalized_symbol=normalized_symbol,
            start_date=chunk_start,
            end_date=chunk_end,
            client=client,
            received_at=received_at,
            timeout=timeout,
        )
        last_http_status = chunk_result.http_status
        if chunk_result.status in (FetchStatus.HTTP_ERROR, FetchStatus.PARSE_ERROR):
            return chunk_result
        for bar in chunk_result.bars:
            merged[bar.trading_date] = bar

    ordered = tuple(merged[day] for day in sorted(merged))
    if not ordered:
        return DailyBarsFetchResult(
            provider=PROVIDER_BINANCE,
            symbol=normalized_symbol,
            status=FetchStatus.EMPTY,
            currency="USDT",
            adjustment_mode=ADJUSTMENT_RAW,
            http_status=last_http_status,
            error_code="BINANCE_EMPTY_BARS",
            error_message="Binance returned no klines for requested UTC date range",
            received_at=received_at,
            split_status=SPLIT_STATUS_NOT_APPLICABLE,
        )

    return DailyBarsFetchResult(
        provider=PROVIDER_BINANCE,
        symbol=normalized_symbol,
        status=FetchStatus.OK,
        bars=ordered,
        currency="USDT",
        adjustment_mode=ADJUSTMENT_RAW,
        http_status=last_http_status,
        received_at=received_at,
        split_status=SPLIT_STATUS_NOT_APPLICABLE,
    )
