from __future__ import annotations

from datetime import date, datetime, timedelta, timezone
from decimal import Decimal
import json
import os
from pathlib import Path
import subprocess
import sys
import unittest
from unittest.mock import patch

import httpx

from services.decision_price import (
    ADJUSTMENT_RAW,
    ADJUSTMENT_SPLIT_ADJ,
    ALGORITHM_OUTCOME,
    ALGORITHM_TOUCH,
    BarInput,
    FetchStatus,
    FinnhubCircuitBreaker,
    KIND_BETTER_PRICE,
    KIND_OUTCOME_7D,
    KIND_OUTCOME_30D,
    PROVIDER_BINANCE,
    PROVIDER_FINNHUB,
    PROVIDER_YAHOO,
    SplitEventData,
    better_price_window_end,
    compute_backfill_window,
    direction_for_intended_action,
    evaluate_better_price,
    evaluate_outcome,
    evaluate_touch,
    fetch_binance_daily_bars,
    fetch_finnhub_daily_bars,
    fetch_us_daily_bars,
    fetch_yahoo_daily_bars,
    get_finnhub_api_key,
    is_terminal_result,
    last_closed_trading_date,
    next_trading_date_after,
    normalize_binance_symbol,
    normalize_us_symbol,
    outcome_target_date,
    previous_trading_date,
    reset_finnhub_key_provider,
    resolve_finnhub_api_key,
    set_finnhub_key_provider,
    should_stop_reevaluating,
)


FIXTURE_DIR = Path(__file__).resolve().parent / "fixtures" / "decision_price"


def _load_fixture(name: str):
    return json.loads((FIXTURE_DIR / name).read_text(encoding="utf-8"))


def _make_bar(
    trading_date: date,
    *,
    high: str = "105",
    low: str = "95",
    close: str = "100",
    currency: str | None = "USD",
    provider: str = PROVIDER_YAHOO,
    adjustment_mode: str = ADJUSTMENT_SPLIT_ADJ,
    received_at: datetime | None = None,
) -> BarInput:
    return BarInput(
        provider=provider,
        trading_date=trading_date,
        high_price=Decimal(high),
        low_price=Decimal(low),
        close_price=Decimal(close),
        currency=currency,
        adjustment_mode=adjustment_mode,
        received_at=received_at or datetime(2026, 1, 14, 0, 0, tzinfo=timezone.utc),
    )


class DecisionPriceImportHygieneTests(unittest.TestCase):
    def test_pure_package_does_not_import_legacy_providers_or_mutate_proxy(self):
        backend_dir = Path(__file__).resolve().parents[1]
        script = "\n".join(
            (
                "import os, sys",
                "before_no_proxy = os.environ.get('NO_PROXY')",
                "import services.decision_price",
                "import services.decision_price.clients",
                "import services.decision_price.evaluate",
                "import services.decision_price.credentials",
                "forbidden = [",
                "    'services.providers',",
                "    'services.providers.akshare_provider',",
                "    'services.providers.binance_provider',",
                "    'services.providers.finnhub_provider',",
                "    'services.providers.yfinance_provider',",
                "    'services.market_data_service',",
                "    'services.market_data_orchestrator',",
                "    'services.market_calendar',",
                "    'yfinance',",
                "    'akshare',",
                "    'pandas',",
                "]",
                "loaded = [m for m in forbidden if m in sys.modules]",
                "assert loaded == [], f'Forbidden modules loaded: {loaded}'",
                "assert os.environ.get('NO_PROXY') == before_no_proxy",
            )
        )
        env = os.environ.copy()
        env.pop("NO_PROXY", None)
        env["PYTHONPATH"] = str(backend_dir)
        completed = subprocess.run(
            [sys.executable, "-c", script],
            cwd=backend_dir,
            env=env,
            capture_output=True,
            text=True,
            check=False,
        )
        self.assertEqual(completed.returncode, 0, completed.stderr or completed.stdout)


class DecisionPriceCredentialsTests(unittest.TestCase):
    def tearDown(self):
        reset_finnhub_key_provider()

    def test_default_provider_reads_managed_env_var(self):
        with patch.dict(os.environ, {"FINNHUB_API_KEY": "  demo-secret-key  "}, clear=False):
            resolution = resolve_finnhub_api_key()
            self.assertTrue(resolution.configured)
            self.assertEqual(resolution.api_key, "demo-secret-key")
            self.assertIsNone(resolution.error_code)
            self.assertEqual(get_finnhub_api_key(), "demo-secret-key")
            self.assertNotIn("demo-secret-key", repr(resolution))

        with patch.dict(os.environ, {"FINNHUB_API_KEY": "   "}, clear=False):
            self.assertIsNone(get_finnhub_api_key())

    def test_custom_provider_registration_and_exception_returns_none_without_leak(self):
        class FakeHttpError(Exception):
            status_code = 503

        def broken_provider(_db):
            raise FakeHttpError("vault secret=super-secret-value")

        with patch.dict(os.environ, {"FINNHUB_API_KEY": "env-should-not-bypass"}, clear=False):
            set_finnhub_key_provider(broken_provider)
            resolution = resolve_finnhub_api_key(db="fake-session")
            self.assertIsNone(resolution.api_key)
            self.assertFalse(resolution.configured)
            self.assertEqual(resolution.error_code, "CREDENTIAL_PROVIDER_HTTP_503")
            self.assertNotIn("super-secret-value", repr(resolution))
            self.assertNotIn("super-secret-value", resolution.error_code)
            self.assertIsNone(get_finnhub_api_key(db="fake-session"))

        set_finnhub_key_provider(lambda _db: "  vault-key-123  ")
        self.assertEqual(get_finnhub_api_key(db="fake-session"), "vault-key-123")

        set_finnhub_key_provider(lambda _db: 12345)  # type: ignore[arg-type,return-value]
        bad_return = resolve_finnhub_api_key()
        self.assertIsNone(bad_return.api_key)
        self.assertEqual(bad_return.error_code, "CREDENTIAL_PROVIDER_INVALID_RETURN")

        with self.assertRaises(TypeError):
            set_finnhub_key_provider("not-callable")  # type: ignore[arg-type]

        reset_finnhub_key_provider()
        with patch.dict(os.environ, {"FINNHUB_API_KEY": "restored-env-key"}, clear=False):
            self.assertEqual(get_finnhub_api_key(), "restored-env-key")


class DecisionPriceClientsTests(unittest.TestCase):
    def test_symbol_normalization(self):
        self.assertEqual(normalize_us_symbol(" aapl "), "AAPL")
        self.assertEqual(normalize_us_symbol("brk.b"), "BRK.B")
        with self.assertRaises(ValueError):
            normalize_us_symbol("AAPL/../evil")
        with self.assertRaises(ValueError):
            normalize_us_symbol("")

        self.assertEqual(normalize_binance_symbol("btc"), "BTCUSDT")
        self.assertEqual(normalize_binance_symbol("BTCUSDT"), "BTCUSDT")
        self.assertEqual(normalize_binance_symbol("btc/usdt"), "BTCUSDT")
        self.assertEqual(normalize_binance_symbol("BTC-USD"), "BTCUSDT")
        with self.assertRaises(ValueError):
            normalize_binance_symbol("BTC/EUR")

    def test_finnhub_ok_parses_bars_and_uses_header_token(self):
        fixture = _load_fixture("finnhub_aapl_ok.json")
        captured: list[httpx.Request] = []

        def handler(request: httpx.Request) -> httpx.Response:
            captured.append(request)
            return httpx.Response(200, json=fixture)

        now = datetime(2026, 1, 14, 0, 5, tzinfo=timezone.utc)
        with httpx.Client(transport=httpx.MockTransport(handler)) as client:
            result = fetch_finnhub_daily_bars(
                "AAPL",
                date(2026, 1, 5),
                date(2026, 1, 13),
                api_key="finnhub-secret-key",
                client=client,
                circuit_breaker=FinnhubCircuitBreaker(),
                now=now,
            )

        self.assertEqual(result.status, FetchStatus.OK)
        self.assertEqual(result.provider, PROVIDER_FINNHUB)
        self.assertEqual(result.currency, "USD")
        self.assertEqual(result.adjustment_mode, ADJUSTMENT_SPLIT_ADJ)
        self.assertEqual(len(result.bars), 7)
        self.assertEqual(result.bars[0].trading_date, date(2026, 1, 5))
        self.assertEqual(result.bars[0].low_price, Decimal("188.5"))
        self.assertEqual(result.bars[-1].trading_date, date(2026, 1, 13))
        self.assertEqual(result.bars[-1].close_price, Decimal("195.0"))
        self.assertEqual(len(captured), 1)
        self.assertEqual(captured[0].headers.get("x-finnhub-token"), "finnhub-secret-key")
        self.assertNotIn("token=", str(captured[0].url))

    def test_finnhub_403_trips_same_ny_day_circuit_breaker_and_resets_next_day(self):
        forbidden_payload = _load_fixture("finnhub_forbidden_403.json")
        ok_payload = _load_fixture("finnhub_aapl_ok.json")
        call_count = 0

        def handler(_request: httpx.Request) -> httpx.Response:
            nonlocal call_count
            call_count += 1
            if call_count == 1:
                return httpx.Response(403, json=forbidden_payload)
            return httpx.Response(200, json=ok_payload)

        breaker = FinnhubCircuitBreaker()
        day1 = datetime(2026, 1, 14, 23, 40, tzinfo=timezone.utc)  # 2026-01-14 18:40 EST
        day1_later = datetime(2026, 1, 15, 4, 30, tzinfo=timezone.utc)  # 2026-01-14 23:30 EST (same NY day)
        day2 = datetime(2026, 1, 15, 23, 40, tzinfo=timezone.utc)  # 2026-01-15 18:40 EST (next NY day)

        with httpx.Client(transport=httpx.MockTransport(handler)) as client:
            first = fetch_finnhub_daily_bars(
                "AAPL",
                date(2026, 1, 5),
                date(2026, 1, 13),
                api_key="free-key",
                client=client,
                circuit_breaker=breaker,
                now=day1,
            )
            self.assertEqual(first.status, FetchStatus.HTTP_ERROR)
            self.assertEqual(first.http_status, 403)
            self.assertEqual(first.error_code, "FINNHUB_HTTP_403")
            self.assertTrue(breaker.is_open(day1))
            self.assertTrue(breaker.is_open(day1_later))
            self.assertNotIn("free-key", first.error_message or "")

            second = fetch_finnhub_daily_bars(
                "MSFT",
                date(2026, 1, 5),
                date(2026, 1, 13),
                api_key="free-key",
                client=client,
                circuit_breaker=breaker,
                now=day1_later,
            )
            self.assertEqual(second.status, FetchStatus.HTTP_ERROR)
            self.assertEqual(second.error_code, "FINNHUB_CIRCUIT_OPEN")
            self.assertEqual(call_count, 1)  # Did NOT call Finnhub again on same NY day

            third = fetch_finnhub_daily_bars(
                "AAPL",
                date(2026, 1, 5),
                date(2026, 1, 13),
                api_key="free-key",
                client=client,
                circuit_breaker=breaker,
                now=day2,
            )
            self.assertEqual(third.status, FetchStatus.OK)
            self.assertEqual(call_count, 2)

        # 401 also trips the circuit breaker
        breaker_401 = FinnhubCircuitBreaker()
        with httpx.Client(transport=httpx.MockTransport(lambda _r: httpx.Response(401, json=forbidden_payload))) as client:
            unauth = fetch_finnhub_daily_bars(
                "AAPL",
                date(2026, 1, 5),
                date(2026, 1, 13),
                api_key="bad-key",
                client=client,
                circuit_breaker=breaker_401,
                now=day1,
            )
            self.assertEqual(unauth.status, FetchStatus.HTTP_ERROR)
            self.assertEqual(unauth.http_status, 401)
            self.assertTrue(breaker_401.is_open(day1))

    def test_finnhub_no_data_network_and_parse_errors(self):
        no_data = _load_fixture("finnhub_no_data.json")
        with httpx.Client(transport=httpx.MockTransport(lambda _r: httpx.Response(200, json=no_data))) as client:
            res = fetch_finnhub_daily_bars(
                "AAPL",
                date(2026, 1, 5),
                date(2026, 1, 13),
                api_key="k",
                client=client,
                circuit_breaker=FinnhubCircuitBreaker(),
            )
            self.assertEqual(res.status, FetchStatus.EMPTY)
            self.assertEqual(res.error_code, "FINNHUB_NO_DATA")

        def raise_connect(_r: httpx.Request) -> httpx.Response:
            raise httpx.ConnectTimeout("timeout")

        with httpx.Client(transport=httpx.MockTransport(raise_connect)) as client:
            net = fetch_finnhub_daily_bars(
                "AAPL",
                date(2026, 1, 5),
                date(2026, 1, 13),
                api_key="k",
                client=client,
                circuit_breaker=FinnhubCircuitBreaker(),
            )
            self.assertEqual(net.status, FetchStatus.HTTP_ERROR)
            self.assertEqual(net.error_code, "FINNHUB_NETWORK_ConnectTimeout")

        bad_len = {"s": "ok", "t": [1767571200], "o": [10, 11], "h": [12], "l": [9], "c": [11]}
        with httpx.Client(transport=httpx.MockTransport(lambda _r: httpx.Response(200, json=bad_len))) as client:
            res = fetch_finnhub_daily_bars(
                "AAPL",
                date(2026, 1, 5),
                date(2026, 1, 13),
                api_key="k",
                client=client,
                circuit_breaker=FinnhubCircuitBreaker(),
            )
            self.assertEqual(res.status, FetchStatus.PARSE_ERROR)
            self.assertEqual(res.error_code, "FINNHUB_LENGTH_MISMATCH")

        inverted = {"s": "ok", "t": [1767571200], "o": [10], "h": [8], "l": [9], "c": [10]}
        with httpx.Client(transport=httpx.MockTransport(lambda _r: httpx.Response(200, json=inverted))) as client:
            res = fetch_finnhub_daily_bars(
                "AAPL",
                date(2026, 1, 5),
                date(2026, 1, 13),
                api_key="k",
                client=client,
                circuit_breaker=FinnhubCircuitBreaker(),
            )
            self.assertEqual(res.status, FetchStatus.PARSE_ERROR)
            self.assertEqual(res.error_code, "FINNHUB_INVALID_BAR")

    def test_yahoo_ok_and_split_parsing_and_symbol_mapping(self):
        aapl_fixture = _load_fixture("yahoo_aapl_ok.json")
        nvda_fixture = _load_fixture("yahoo_nvda_split.json")
        seen_urls: list[str] = []

        def handler(request: httpx.Request) -> httpx.Response:
            seen_urls.append(str(request.url))
            if "NVDA" in request.url.path:
                return httpx.Response(200, json=nvda_fixture)
            return httpx.Response(200, json=aapl_fixture)

        now = datetime(2026, 1, 14, 0, 5, tzinfo=timezone.utc)
        with httpx.Client(transport=httpx.MockTransport(handler)) as client:
            aapl = fetch_yahoo_daily_bars(
                "BRK.B",
                date(2026, 1, 5),
                date(2026, 1, 13),
                client=client,
                now=now,
            )
            self.assertEqual(aapl.status, FetchStatus.OK)
            self.assertEqual(aapl.provider, PROVIDER_YAHOO)
            self.assertEqual(aapl.currency, "USD")
            self.assertEqual(aapl.adjustment_mode, ADJUSTMENT_SPLIT_ADJ)
            self.assertEqual(aapl.split_status, "OK")
            self.assertEqual(aapl.split_events, ())
            self.assertEqual(len(aapl.bars), 7)
            self.assertEqual(aapl.bars[0].trading_date, date(2026, 1, 5))
            self.assertEqual(aapl.bars[0].adjusted_close, Decimal("190.5"))
            self.assertIn("/chart/BRK-B", seen_urls[0])
            self.assertIn("events=split", seen_urls[0])

            nvda = fetch_yahoo_daily_bars(
                "NVDA",
                date(2026, 1, 5),
                date(2026, 1, 13),
                client=client,
                now=now,
            )
            self.assertEqual(nvda.status, FetchStatus.OK)
            self.assertEqual(nvda.split_status, "OK")
            self.assertEqual(len(nvda.split_events), 1)
            self.assertEqual(nvda.split_events[0].ex_date, date(2026, 1, 8))
            self.assertEqual(nvda.split_events[0].numerator, Decimal("4"))
            self.assertEqual(nvda.split_events[0].denominator, Decimal("1"))
            self.assertEqual(nvda.split_events[0].ratio, "4:1")

    def test_yahoo_distinguishes_http_error_parse_error_and_empty(self):
        with httpx.Client(transport=httpx.MockTransport(lambda _r: httpx.Response(503, text="down"))) as client:
            res = fetch_yahoo_daily_bars("AAPL", date(2026, 1, 5), date(2026, 1, 13), client=client)
            self.assertEqual(res.status, FetchStatus.HTTP_ERROR)
            self.assertEqual(res.split_status, "FETCH_FAILED")

        empty_chart = {
            "chart": {
                "result": [{"meta": {"currency": "USD", "exchangeTimezoneName": "America/New_York"}, "timestamp": []}],
                "error": None,
            }
        }
        with httpx.Client(transport=httpx.MockTransport(lambda _r: httpx.Response(200, json=empty_chart))) as client:
            res = fetch_yahoo_daily_bars("AAPL", date(2026, 1, 5), date(2026, 1, 13), client=client)
            self.assertEqual(res.status, FetchStatus.EMPTY)
            self.assertEqual(res.split_status, "OK")

        missing_ccy = {"chart": {"result": [{"meta": {}, "timestamp": []}], "error": None}}
        with httpx.Client(transport=httpx.MockTransport(lambda _r: httpx.Response(200, json=missing_ccy))) as client:
            res = fetch_yahoo_daily_bars("AAPL", date(2026, 1, 5), date(2026, 1, 13), client=client)
            self.assertEqual(res.status, FetchStatus.PARSE_ERROR)
            self.assertEqual(res.split_status, "FETCH_FAILED")

        chart_error = {"chart": {"result": None, "error": {"code": "Not Found", "description": "No data"}}}
        with httpx.Client(transport=httpx.MockTransport(lambda _r: httpx.Response(200, json=chart_error))) as client:
            res = fetch_yahoo_daily_bars("AAPL", date(2026, 1, 5), date(2026, 1, 13), client=client)
            self.assertEqual(res.status, FetchStatus.HTTP_ERROR)
            self.assertEqual(res.error_code, "YAHOO_CHART_ERROR")
            self.assertEqual(res.split_status, "FETCH_FAILED")

        # All-null holiday placeholder bar is skipped, partial-null bar is PARSE_ERROR
        all_null_plus_valid = {
            "chart": {
                "result": [
                    {
                        "meta": {"currency": "USD", "exchangeTimezoneName": "America/New_York"},
                        "timestamp": [1767623400, 1767709800],
                        "indicators": {
                            "quote": [
                                {
                                    "open": [None, 191.5],
                                    "high": [None, 194.0],
                                    "low": [None, 190.0],
                                    "close": [None, 192.5],
                                    "volume": [None, 1000],
                                }
                            ]
                        },
                    }
                ],
                "error": None,
            }
        }
        with httpx.Client(transport=httpx.MockTransport(lambda _r: httpx.Response(200, json=all_null_plus_valid))) as client:
            res = fetch_yahoo_daily_bars("AAPL", date(2026, 1, 5), date(2026, 1, 13), client=client)
            self.assertEqual(res.status, FetchStatus.OK)
            self.assertEqual(len(res.bars), 1)
            self.assertEqual(res.bars[0].trading_date, date(2026, 1, 6))

        partial_null = {
            "chart": {
                "result": [
                    {
                        "meta": {"currency": "USD", "exchangeTimezoneName": "America/New_York"},
                        "timestamp": [1767623400],
                        "indicators": {
                            "quote": [{"open": [190.0], "high": [None], "low": [188.0], "close": [189.0]}]
                        },
                    }
                ],
                "error": None,
            }
        }
        with httpx.Client(transport=httpx.MockTransport(lambda _r: httpx.Response(200, json=partial_null))) as client:
            res = fetch_yahoo_daily_bars("AAPL", date(2026, 1, 5), date(2026, 1, 13), client=client)
            self.assertEqual(res.status, FetchStatus.PARSE_ERROR)
            self.assertEqual(res.error_code, "YAHOO_INVALID_BAR")

    def test_fetch_us_daily_bars_fallback_after_finnhub_403_and_split_fetch_on_finnhub_ok(self):
        finnhub_ok = _load_fixture("finnhub_aapl_ok.json")
        finnhub_403 = _load_fixture("finnhub_forbidden_403.json")
        yahoo_ok = _load_fixture("yahoo_aapl_ok.json")
        yahoo_split = _load_fixture("yahoo_nvda_split.json")

        calls: list[str] = []

        def handler_403(request: httpx.Request) -> httpx.Response:
            calls.append(request.url.host)
            if request.url.host == "finnhub.io":
                return httpx.Response(403, json=finnhub_403)
            return httpx.Response(200, json=yahoo_ok)

        breaker = FinnhubCircuitBreaker()
        now = datetime(2026, 1, 14, 23, 45, tzinfo=timezone.utc)
        with httpx.Client(transport=httpx.MockTransport(handler_403)) as client:
            first = fetch_us_daily_bars(
                "AAPL",
                date(2026, 1, 5),
                date(2026, 1, 13),
                finnhub_api_key="free-key",
                client=client,
                circuit_breaker=breaker,
                now=now,
            )
            self.assertEqual(first.bars_result.provider, PROVIDER_YAHOO)
            self.assertEqual(first.bars_result.status, FetchStatus.OK)
            self.assertEqual(first.split_status, "OK")
            self.assertEqual(calls, ["finnhub.io", "query1.finance.yahoo.com"])

            second = fetch_us_daily_bars(
                "MSFT",
                date(2026, 1, 5),
                date(2026, 1, 13),
                finnhub_api_key="free-key",
                client=client,
                circuit_breaker=breaker,
                now=now,
            )
            self.assertEqual(second.bars_result.provider, PROVIDER_YAHOO)
            self.assertIsNone(second.finnhub_result)
            self.assertEqual(calls, ["finnhub.io", "query1.finance.yahoo.com", "query1.finance.yahoo.com"])

        # Finnhub OK still queries Yahoo for split events
        def handler_ok(request: httpx.Request) -> httpx.Response:
            if request.url.host == "finnhub.io":
                return httpx.Response(200, json=finnhub_ok)
            return httpx.Response(200, json=yahoo_split)

        with httpx.Client(transport=httpx.MockTransport(handler_ok)) as client:
            outcome = fetch_us_daily_bars(
                "NVDA",
                date(2026, 1, 5),
                date(2026, 1, 13),
                finnhub_api_key="paid-key",
                client=client,
                circuit_breaker=FinnhubCircuitBreaker(),
                now=now,
            )
            self.assertEqual(outcome.bars_result.provider, PROVIDER_FINNHUB)
            self.assertEqual(outcome.bars_result.status, FetchStatus.OK)
            self.assertEqual(outcome.split_status, "OK")
            self.assertEqual(len(outcome.split_events), 1)
            self.assertEqual(outcome.split_events[0].ex_date, date(2026, 1, 8))

        # Finnhub OK + Yahoo split fetch failure -> split_status is FETCH_FAILED
        def handler_split_fail(request: httpx.Request) -> httpx.Response:
            if request.url.host == "finnhub.io":
                return httpx.Response(200, json=finnhub_ok)
            return httpx.Response(503, text="yahoo unavailable")

        with httpx.Client(transport=httpx.MockTransport(handler_split_fail)) as client:
            outcome = fetch_us_daily_bars(
                "AAPL",
                date(2026, 1, 5),
                date(2026, 1, 13),
                finnhub_api_key="paid-key",
                client=client,
                circuit_breaker=FinnhubCircuitBreaker(),
                now=now,
            )
            self.assertEqual(outcome.bars_result.status, FetchStatus.OK)
            self.assertEqual(outcome.split_status, "FETCH_FAILED")
            self.assertEqual(outcome.split_events, ())

        # split_start_date widens Yahoo query period1 while keeping bars strictly in [start_date, end_date]
        seen_period1: list[int] = []

        def handler_split_window(request: httpx.Request) -> httpx.Response:
            if request.url.host == "finnhub.io":
                return httpx.Response(200, json=finnhub_ok)
            p1 = int(request.url.params["period1"])
            seen_period1.append(p1)
            # Only return the 2026-01-08 split if period1 covers 2026-01-08 (1767830400)
            if p1 <= 1767830400:
                return httpx.Response(200, json=yahoo_split)
            return httpx.Response(200, json=yahoo_ok)

        with httpx.Client(transport=httpx.MockTransport(handler_split_window)) as client:
            yahoo_only = fetch_yahoo_daily_bars(
                "NVDA",
                date(2026, 1, 12),
                date(2026, 1, 13),
                split_start_date=date(2026, 1, 5),
                split_end_date=date(2026, 1, 14),
                client=client,
                now=now,
            )
            self.assertEqual(yahoo_only.status, FetchStatus.OK)
            self.assertEqual([b.trading_date for b in yahoo_only.bars], [date(2026, 1, 12), date(2026, 1, 13)])
            self.assertEqual(len(yahoo_only.split_events), 1)
            self.assertEqual(yahoo_only.split_events[0].ex_date, date(2026, 1, 8))

            finnhub_plus_split = fetch_us_daily_bars(
                "NVDA",
                date(2026, 1, 12),
                date(2026, 1, 13),
                finnhub_api_key="paid-key",
                split_start_date=date(2026, 1, 5),
                split_end_date=date(2026, 1, 14),
                client=client,
                circuit_breaker=FinnhubCircuitBreaker(),
                now=now,
            )
            self.assertEqual(finnhub_plus_split.bars_result.provider, PROVIDER_FINNHUB)
            self.assertEqual(
                [b.trading_date for b in finnhub_plus_split.bars_result.bars],
                [date(2026, 1, 12), date(2026, 1, 13)],
            )
            self.assertEqual(len(finnhub_plus_split.split_events), 1)
            self.assertEqual(finnhub_plus_split.split_events[0].ex_date, date(2026, 1, 8))
            self.assertTrue(all(p1 <= 1767571200 for p1 in seen_period1))

    def test_binance_ok_errors_empty_and_misaligned_open_time(self):
        ok_fixture = _load_fixture("binance_btcusdt_ok.json")
        err_fixture = _load_fixture("binance_error_400.json")
        misaligned_fixture = _load_fixture("binance_misaligned_open_time.json")
        seen_params: list[dict[str, str]] = []

        def ok_handler(request: httpx.Request) -> httpx.Response:
            seen_params.append(dict(request.url.params))
            return httpx.Response(200, json=ok_fixture)

        now = datetime(2026, 1, 13, 0, 5, tzinfo=timezone.utc)
        with httpx.Client(transport=httpx.MockTransport(ok_handler)) as client:
            res = fetch_binance_daily_bars(
                "BTC",
                date(2026, 1, 5),
                date(2026, 1, 12),
                client=client,
                now=now,
            )
            self.assertEqual(res.status, FetchStatus.OK)
            self.assertEqual(res.provider, PROVIDER_BINANCE)
            self.assertEqual(res.symbol, "BTCUSDT")
            self.assertEqual(res.currency, "USDT")
            self.assertEqual(res.adjustment_mode, ADJUSTMENT_RAW)
            self.assertEqual(len(res.bars), 8)
            self.assertEqual(res.bars[0].trading_date, date(2026, 1, 5))
            self.assertEqual(res.bars[0].low_price, Decimal("91000.00"))
            self.assertEqual(res.bars[-1].trading_date, date(2026, 1, 12))
            self.assertEqual(seen_params[0]["interval"], "1d")
            self.assertEqual(int(seen_params[0]["startTime"]) % 86_400_000, 0)

        with httpx.Client(transport=httpx.MockTransport(lambda _r: httpx.Response(400, json=err_fixture))) as client:
            err = fetch_binance_daily_bars("BADCOIN", date(2026, 1, 5), date(2026, 1, 12), client=client)
            self.assertEqual(err.status, FetchStatus.HTTP_ERROR)
            self.assertEqual(err.http_status, 400)
            self.assertEqual(err.error_code, "BINANCE_HTTP_400")
            self.assertIn("-1121", err.error_message or "")

        def raise_timeout(_request: httpx.Request) -> httpx.Response:
            raise httpx.ReadTimeout("timed out")

        with httpx.Client(transport=httpx.MockTransport(raise_timeout)) as client:
            net_err = fetch_binance_daily_bars("BTC", date(2026, 1, 5), date(2026, 1, 12), client=client)
            self.assertEqual(net_err.status, FetchStatus.HTTP_ERROR)
            self.assertEqual(net_err.error_code, "BINANCE_NETWORK_ReadTimeout")

        with httpx.Client(transport=httpx.MockTransport(lambda _r: httpx.Response(200, json=[]))) as client:
            empty = fetch_binance_daily_bars("BTC", date(2026, 1, 5), date(2026, 1, 12), client=client)
            self.assertEqual(empty.status, FetchStatus.EMPTY)
            self.assertEqual(empty.error_code, "BINANCE_EMPTY_BARS")

        with httpx.Client(
            transport=httpx.MockTransport(lambda _r: httpx.Response(200, json=misaligned_fixture))
        ) as client:
            misaligned = fetch_binance_daily_bars("BTC", date(2026, 1, 5), date(2026, 1, 12), client=client)
            self.assertEqual(misaligned.status, FetchStatus.PARSE_ERROR)
            self.assertEqual(misaligned.error_code, "BINANCE_MISALIGNED_OPEN_TIME")

    def test_long_range_requests_are_chunked_to_max_40_days(self):
        request_count = 0

        def handler(request: httpx.Request) -> httpx.Response:
            nonlocal request_count
            request_count += 1
            start_ms = int(request.url.params["startTime"])
            end_ms = int(request.url.params["endTime"])
            span_days = ((end_ms - start_ms) // 86_400_000) + 1
            self.assertLessEqual(span_days, 40)
            return httpx.Response(
                200,
                json=[
                    [start_ms, "100", "110", "90", "105", "10", start_ms + 86_399_999, "0", 1, "0", "0", "0"]
                ],
            )

        with httpx.Client(transport=httpx.MockTransport(handler)) as client:
            res = fetch_binance_daily_bars(
                "BTC",
                date(2026, 1, 1),
                date(2026, 2, 20),  # 51 days -> 2 chunks
                client=client,
            )
            self.assertEqual(res.status, FetchStatus.OK)
            self.assertEqual(request_count, 2)


class DecisionPriceEvaluatePureTests(unittest.TestCase):
    def test_calendar_and_window_helpers(self):
        # US regular close boundary at 16:00 America/New_York
        before_close = datetime(2026, 1, 6, 20, 59, tzinfo=timezone.utc)  # 15:59 EST
        at_close = datetime(2026, 1, 6, 21, 0, tzinfo=timezone.utc)  # 16:00 EST
        sunday = datetime(2026, 1, 11, 18, 0, tzinfo=timezone.utc)
        self.assertEqual(last_closed_trading_date("US", before_close), date(2026, 1, 5))
        self.assertEqual(last_closed_trading_date("US", at_close), date(2026, 1, 6))
        self.assertEqual(last_closed_trading_date("US", sunday), date(2026, 1, 9))

        # Crypto closes at UTC midnight, so last closed is always UTC yesterday
        self.assertEqual(
            last_closed_trading_date("CRYPTO", datetime(2026, 1, 6, 0, 0, 1, tzinfo=timezone.utc)),
            date(2026, 1, 5),
        )
        self.assertIsNone(last_closed_trading_date("HK", at_close))

        # Next trading date skips impulse day, weekend, and MLK Day (2026-01-19)
        self.assertEqual(
            next_trading_date_after("US", datetime(2026, 1, 16, 15, 0, tzinfo=timezone.utc)),
            date(2026, 1, 20),
        )
        self.assertEqual(previous_trading_date("US", date(2026, 1, 20)), date(2026, 1, 16))
        self.assertEqual(
            next_trading_date_after("CRYPTO", datetime(2026, 1, 5, 23, 59, tzinfo=timezone.utc)),
            date(2026, 1, 6),
        )

        # 5 trading days after cooldown_until (Mon Jan 5 + 24h -> Tue Jan 6 -> 5th trading day = Tue Jan 13)
        self.assertEqual(
            better_price_window_end("US", datetime(2026, 1, 6, 15, 0, tzinfo=timezone.utc)),
            date(2026, 1, 13),
        )
        # 720h cooldown backfill window covers full d1 beyond +35d
        occ = datetime(2026, 1, 5, 15, 0, tzinfo=timezone.utc)
        cd_720h = occ + timedelta(hours=720)  # 2026-02-04
        d1_720h = better_price_window_end("US", cd_720h)
        self.assertEqual(d1_720h, date(2026, 2, 11))
        bf_window = compute_backfill_window("US", occ, cd_720h, date(2026, 2, 20))
        self.assertEqual(bf_window, (date(2026, 1, 2), date(2026, 2, 11)))

        # Outcome target date: 7d and 30d calendar days, rolling back over weekend
        self.assertEqual(outcome_target_date("US", occ, 7), date(2026, 1, 12))
        self.assertEqual(outcome_target_date("US", occ, 30), date(2026, 2, 4))
        occ_fri = datetime(2026, 1, 2, 15, 0, tzinfo=timezone.utc)  # +30d = Sun 2026-02-01 -> Fri Jan 30
        self.assertEqual(outcome_target_date("US", occ_fri, 30), date(2026, 1, 30))
        self.assertEqual(outcome_target_date("CRYPTO", occ, 7), date(2026, 1, 12))
        self.assertEqual(outcome_target_date("CRYPTO", occ, 30), date(2026, 2, 4))

        # Action directions
        self.assertEqual(direction_for_intended_action("BUY"), "BELOW")
        self.assertEqual(direction_for_intended_action("ADD"), "BELOW")
        self.assertEqual(direction_for_intended_action("SELL"), "ABOVE")
        self.assertEqual(direction_for_intended_action("REDUCE"), "ABOVE")
        self.assertEqual(direction_for_intended_action("SHORT"), "ABOVE")
        self.assertIsNone(direction_for_intended_action("OTHER"))

    def test_evaluate_touch_touched_not_touched_and_earliest_match(self):
        occ = datetime(2026, 1, 5, 15, 0, tzinfo=timezone.utc)
        cd = occ + timedelta(hours=24)  # d0 = 2026-01-06, d1 = 2026-01-13
        trading_days = [
            date(2026, 1, 6),
            date(2026, 1, 7),
            date(2026, 1, 8),
            date(2026, 1, 9),
            date(2026, 1, 12),
            date(2026, 1, 13),
        ]

        # Complete closed window, none touched -> NOT_TOUCHED
        high_bars = [_make_bar(d, high="210", low="195", close="200") for d in trading_days]
        not_touched = evaluate_better_price(
            market="US",
            intended_action="BUY",
            seen_price=Decimal("190"),
            seen_price_currency="USD",
            occurred_at=occ,
            cooldown_until=cd,
            bars=high_bars,
            last_closed_date=date(2026, 1, 13),
            impulse_version_no=2,
        )
        assert not_touched is not None
        self.assertEqual(not_touched.result, "NOT_TOUCHED")
        self.assertEqual(not_touched.reason_code, "")
        self.assertEqual(not_touched.algorithm, ALGORITHM_TOUCH)
        self.assertEqual(not_touched.kind, KIND_BETTER_PRICE)
        self.assertTrue(not_touched.is_terminal)
        self.assertEqual(len(not_touched.inputs_hash), 64)
        self.assertEqual(not_touched.evaluation_snapshot["impulse_version_no"], 2)
        self.assertEqual(not_touched.evaluation_snapshot["dir"], "BELOW")
        self.assertEqual(not_touched.evaluation_snapshot["P"], "190")
        self.assertEqual(not_touched.evaluation_snapshot["u"], "USD")
        self.assertEqual(not_touched.evaluation_snapshot["d0"], "2026-01-06")
        self.assertEqual(not_touched.evaluation_snapshot["d1"], "2026-01-13")
        self.assertEqual(len(not_touched.evaluation_snapshot["used_bars"]), 6)
        self.assertEqual(
            set(not_touched.evaluation_snapshot["used_bars"][0].keys()),
            {"provider", "trading_date", "high", "low", "close", "currency", "adjustment_mode", "received_at"},
        )

        # Re-evaluating on a later day with identical closed window keeps identical inputs_hash
        not_touched_later = evaluate_better_price(
            market="US",
            intended_action="BUY",
            seen_price=Decimal("190"),
            seen_price_currency="USD",
            occurred_at=occ,
            cooldown_until=cd,
            bars=high_bars,
            last_closed_date=date(2026, 1, 20),
            impulse_version_no=2,
        )
        assert not_touched_later is not None
        self.assertEqual(not_touched_later.inputs_hash, not_touched.inputs_hash)

        # Incomplete/unclosed window STILL returns TOUCHED when an already-closed bar touches P (inclusive <=)
        partial_bars = [
            _make_bar(date(2026, 1, 6), high="196", low="191", close="194", provider=PROVIDER_FINNHUB),
            _make_bar(date(2026, 1, 7), high="195", low="190", close="192", provider=PROVIDER_FINNHUB),
            _make_bar(date(2026, 1, 8), high="194", low="185", close="188", provider=PROVIDER_YAHOO),
        ]
        touched = evaluate_better_price(
            market="US",
            intended_action="ADD",
            seen_price=Decimal("190"),
            seen_price_currency="USD",
            occurred_at=occ,
            cooldown_until=cd,
            bars=partial_bars,
            last_closed_date=date(2026, 1, 8),  # before d1 (2026-01-13)
        )
        assert touched is not None
        self.assertEqual(touched.result, "TOUCHED")
        self.assertEqual(touched.evaluation_snapshot["touched_date"], "2026-01-07")
        self.assertEqual(touched.evaluation_snapshot["touched_provider"], PROVIDER_FINNHUB)

        # SELL / ABOVE direction (inclusive >=)
        sell_touched = evaluate_better_price(
            market="US",
            intended_action="SELL",
            seen_price=Decimal("196"),
            seen_price_currency="USD",
            occurred_at=occ,
            cooldown_until=cd,
            bars=partial_bars,
            last_closed_date=date(2026, 1, 8),
        )
        assert sell_touched is not None
        self.assertEqual(sell_touched.result, "TOUCHED")
        self.assertEqual(sell_touched.evaluation_snapshot["dir"], "ABOVE")
        self.assertEqual(sell_touched.evaluation_snapshot["touched_date"], "2026-01-06")

        # OTHER intended_action is not evaluated
        self.assertIsNone(
            evaluate_better_price(
                market="US",
                intended_action="OTHER",
                seen_price=Decimal("190"),
                seen_price_currency="USD",
                occurred_at=occ,
                cooldown_until=cd,
                bars=high_bars,
                last_closed_date=date(2026, 1, 13),
            )
        )

    def test_evaluate_touch_missing_day_temp_closure_and_unclosed_window(self):
        occ = datetime(2026, 1, 5, 15, 0, tzinfo=timezone.utc)
        cd = occ + timedelta(hours=24)  # d0=2026-01-06, d1=2026-01-13
        wm_time = datetime(2026, 1, 13, 23, 35, tzinfo=timezone.utc)

        # Simulate an unexpected temporary closure on Thu 2026-01-08 (missing 1 expected session)
        bars_missing_one = [
            _make_bar(d, high="210", low="195", close="200")
            for d in [date(2026, 1, 6), date(2026, 1, 7), date(2026, 1, 9), date(2026, 1, 12), date(2026, 1, 13)]
        ]
        res_missing = evaluate_better_price(
            market="US",
            intended_action="BUY",
            seen_price=Decimal("190"),
            seen_price_currency="USD",
            occurred_at=occ,
            cooldown_until=cd,
            bars=bars_missing_one,
            last_closed_date=date(2026, 1, 13),
            watermark_last_success_at=wm_time,
        )
        assert res_missing is not None
        self.assertEqual(res_missing.result, "UNKNOWN")
        self.assertEqual(res_missing.reason_code, "INCOMPLETE")
        self.assertEqual(res_missing.evaluation_snapshot["missing_count"], 1)
        self.assertEqual(res_missing.evaluation_snapshot["missing_sessions"], ["2026-01-08"])
        self.assertEqual(res_missing.evaluation_snapshot["watermark_last_success_at"], "2026-01-13T23:35:00Z")

        # Unclosed window: bar on 2026-01-13 is after last_closed_date (2026-01-12) -> ignored!
        bars_with_unclosed_touch = [
            _make_bar(d, high="210", low="195", close="200")
            for d in [date(2026, 1, 6), date(2026, 1, 7), date(2026, 1, 8), date(2026, 1, 9), date(2026, 1, 12)]
        ] + [_make_bar(date(2026, 1, 13), high="195", low="150", close="160")]
        res_unclosed = evaluate_better_price(
            market="US",
            intended_action="BUY",
            seen_price=Decimal("190"),
            seen_price_currency="USD",
            occurred_at=occ,
            cooldown_until=cd,
            bars=bars_with_unclosed_touch,
            last_closed_date=date(2026, 1, 12),
        )
        assert res_unclosed is not None
        self.assertEqual(res_unclosed.result, "UNKNOWN")
        self.assertEqual(res_unclosed.reason_code, "INCOMPLETE")
        self.assertEqual(len(res_unclosed.evaluation_snapshot["used_bars"]), 5)

    def test_evaluate_touch_unit_mismatch_and_splits_and_unsupported_market(self):
        occ = datetime(2026, 1, 5, 15, 0, tzinfo=timezone.utc)
        cd = occ + timedelta(hours=24)

        # BTC seen in USD vs Binance USDT bars -> UNIT_MISMATCH even if low <= seen_price
        crypto_bars = [
            _make_bar(
                date(2026, 1, 6) + timedelta(days=i),
                high="94000",
                low="88000",
                close="91000",
                currency="USDT",
                provider=PROVIDER_BINANCE,
                adjustment_mode=ADJUSTMENT_RAW,
            )
            for i in range(6)
        ]
        mismatch = evaluate_better_price(
            market="CRYPTO",
            intended_action="BUY",
            seen_price=Decimal("92000"),
            seen_price_currency="USD",
            occurred_at=occ,
            cooldown_until=cd,
            bars=crypto_bars,
            last_closed_date=date(2026, 1, 12),
        )
        assert mismatch is not None
        self.assertEqual(mismatch.result, "UNKNOWN")
        self.assertEqual(mismatch.reason_code, "UNIT_MISMATCH")

        # Matching USDT currency succeeds
        crypto_touched = evaluate_better_price(
            market="CRYPTO",
            intended_action="BUY",
            seen_price=Decimal("92000"),
            seen_price_currency="USDT",
            occurred_at=occ,
            cooldown_until=cd,
            bars=crypto_bars,
            last_closed_date=date(2026, 1, 12),
        )
        assert crypto_touched is not None
        self.assertEqual(crypto_touched.result, "TOUCHED")
        self.assertEqual(crypto_touched.evaluation_snapshot["touched_provider"], PROVIDER_BINANCE)

        # US split in (occurred_at_date, latest_received_at_date] -> SPLIT_IN_WINDOW (even after d1!)
        us_bars = [
            _make_bar(
                d,
                high="105",
                low="95",
                close="100",
                received_at=datetime(2026, 2, 5, 0, 0, tzinfo=timezone.utc),  # 2026-02-04 EST
            )
            for d in [
                date(2026, 1, 6),
                date(2026, 1, 7),
                date(2026, 1, 8),
                date(2026, 1, 9),
                date(2026, 1, 12),
                date(2026, 1, 13),
            ]
        ]
        split_after_d1_before_fetch = SplitEventData(
            ex_date=date(2026, 2, 4),  # right-closed boundary == latest_received_ny_date
            numerator=Decimal("4"),
            denominator=Decimal("1"),
            ratio="4:1",
            provider=PROVIDER_YAHOO,
        )
        split_res = evaluate_better_price(
            market="US",
            intended_action="BUY",
            seen_price=Decimal("400"),
            seen_price_currency="USD",
            occurred_at=occ,
            cooldown_until=cd,
            bars=us_bars,
            last_closed_date=date(2026, 2, 4),
            split_events=[split_after_d1_before_fetch],
            split_status="OK",
        )
        assert split_res is not None
        self.assertEqual(split_res.result, "UNKNOWN")
        self.assertEqual(split_res.reason_code, "SPLIT_IN_WINDOW")

        # Split ON occurred_at date (left-open boundary) and split AFTER latest_received_date are comparable
        split_on_occ = SplitEventData(
            ex_date=date(2026, 1, 5),
            numerator=Decimal("4"),
            denominator=Decimal("1"),
            ratio="4:1",
            provider=PROVIDER_YAHOO,
        )
        split_after_received = SplitEventData(
            ex_date=date(2026, 2, 5),
            numerator=Decimal("2"),
            denominator=Decimal("1"),
            ratio="2:1",
            provider=PROVIDER_YAHOO,
        )
        comparable_after_occ_split = evaluate_better_price(
            market="US",
            intended_action="BUY",
            seen_price=Decimal("90"),
            seen_price_currency="USD",
            occurred_at=occ,
            cooldown_until=cd,
            bars=us_bars,
            last_closed_date=date(2026, 2, 4),
            split_events=[split_on_occ, split_after_received],
            split_status="OK",
        )
        assert comparable_after_occ_split is not None
        self.assertEqual(comparable_after_occ_split.result, "NOT_TOUCHED")

        # SELL/REDUCE/SHORT complete window without high >= P -> NOT_TOUCHED
        short_not_touched = evaluate_better_price(
            market="US",
            intended_action="SHORT",
            seen_price=Decimal("110"),
            seen_price_currency="USD",
            occurred_at=occ,
            cooldown_until=cd,
            bars=us_bars,
            last_closed_date=date(2026, 2, 4),
            split_events=(),
            split_status="OK",
        )
        assert short_not_touched is not None
        self.assertEqual(short_not_touched.result, "NOT_TOUCHED")
        self.assertEqual(short_not_touched.evaluation_snapshot["dir"], "ABOVE")

        # Split status unknown for US -> SPLIT_STATUS_UNKNOWN
        split_unknown = evaluate_better_price(
            market="US",
            intended_action="BUY",
            seen_price=Decimal("90"),
            seen_price_currency="USD",
            occurred_at=occ,
            cooldown_until=cd,
            bars=us_bars,
            last_closed_date=date(2026, 2, 4),
            split_events=(),
            split_status="FETCH_FAILED",
        )
        assert split_unknown is not None
        self.assertEqual(split_unknown.result, "UNKNOWN")
        self.assertEqual(split_unknown.reason_code, "SPLIT_STATUS_UNKNOWN")

        # Unsupported market (HK, OTHER) -> UNSUPPORTED_MARKET
        hk = evaluate_touch(
            market="HK",
            reference_price=Decimal("300"),
            reference_currency="HKD",
            direction="BELOW",
            occurred_at=occ,
            window_start=None,
            window_end=None,
            bars=(),
            last_closed_date=None,
        )
        self.assertEqual(hk.result, "UNKNOWN")
        self.assertEqual(hk.reason_code, "UNSUPPORTED_MARKET")

        # Missing reference price -> NO_REFERENCE
        no_ref = evaluate_better_price(
            market="US",
            intended_action="BUY",
            seen_price=None,
            seen_price_currency=None,
            occurred_at=occ,
            cooldown_until=cd,
            bars=us_bars,
            last_closed_date=date(2026, 1, 13),
        )
        assert no_ref is not None
        self.assertEqual(no_ref.result, "UNKNOWN")
        self.assertEqual(no_ref.reason_code, "NO_REFERENCE")

    def test_evaluate_outcome_7d_and_30d_thresholds_and_fallbacks(self):
        occ = datetime(2026, 1, 5, 15, 0, tzinfo=timezone.utc)
        # d0 = 2026-01-06, prev = 2026-01-05, 7d target = 2026-01-12, 30d target = 2026-02-04

        # Exact ±0.5% boundary checks
        for close_str, expected_result in (
            ("100.50", "FLAT"),
            ("99.50", "FLAT"),
            ("100.51", "UP"),
            ("99.49", "DOWN"),
        ):
            res = evaluate_outcome(
                market="US",
                horizon_days=7,
                seen_price=Decimal("100"),
                seen_price_currency="USD",
                occurred_at=occ,
                bars=[_make_bar(date(2026, 1, 12), high="105", low="95", close=close_str)],
                last_closed_date=date(2026, 1, 12),
            )
            self.assertEqual(res.kind, KIND_OUTCOME_7D)
            self.assertEqual(res.algorithm, ALGORITHM_OUTCOME)
            self.assertEqual(res.result, expected_result, f"close={close_str}")
            self.assertEqual(res.evaluation_snapshot["reference_source"], "SEEN_PRICE")

        # No seen_price -> falls back to prev_trading_date (2026-01-05) close for 30d outcome
        bars_30d = [
            _make_bar(date(2026, 1, 5), high="102", low="98", close="100"),
            _make_bar(date(2026, 2, 4), high="112", low="108", close="110"),
        ]
        res_30d = evaluate_outcome(
            market="US",
            horizon_days=30,
            seen_price=None,
            seen_price_currency=None,
            occurred_at=occ,
            bars=bars_30d,
            last_closed_date=date(2026, 2, 4),
        )
        self.assertEqual(res_30d.kind, KIND_OUTCOME_30D)
        self.assertEqual(res_30d.result, "UP")
        self.assertEqual(res_30d.evaluation_snapshot["reference_source"], "PREV_CLOSE")
        self.assertEqual(res_30d.evaluation_snapshot["P"], "100")
        self.assertEqual(res_30d.evaluation_snapshot["change_pct"], "10")
        self.assertEqual(len(res_30d.evaluation_snapshot["used_bars"]), 2)

        # Missing prev_bar when seen_price is None -> INCOMPLETE
        missing_prev = evaluate_outcome(
            market="US",
            horizon_days=30,
            seen_price=None,
            seen_price_currency=None,
            occurred_at=occ,
            bars=[_make_bar(date(2026, 2, 4), high="112", low="108", close="110")],
            last_closed_date=date(2026, 2, 4),
        )
        self.assertEqual(missing_prev.result, "UNKNOWN")
        self.assertEqual(missing_prev.reason_code, "INCOMPLETE")
        self.assertEqual(missing_prev.evaluation_snapshot["missing_sessions"], ["2026-01-05"])

        # Target date not yet closed -> INCOMPLETE
        unclosed_30d = evaluate_outcome(
            market="US",
            horizon_days=30,
            seen_price=Decimal("100"),
            seen_price_currency="USD",
            occurred_at=occ,
            bars=bars_30d,
            last_closed_date=date(2026, 2, 3),
        )
        self.assertEqual(unclosed_30d.result, "UNKNOWN")
        self.assertEqual(unclosed_30d.reason_code, "INCOMPLETE")

        # CRYPTO seen_price in USD vs USDT bar -> UNIT_MISMATCH (no 1:1 conversion, no silent fallback)
        crypto_mismatch = evaluate_outcome(
            market="CRYPTO",
            horizon_days=7,
            seen_price=Decimal("92000"),
            seen_price_currency="USD",
            occurred_at=occ,
            bars=[
                _make_bar(
                    date(2026, 1, 5),
                    high="93000",
                    low="91000",
                    close="92500",
                    currency="USDT",
                    provider=PROVIDER_BINANCE,
                    adjustment_mode=ADJUSTMENT_RAW,
                ),
                _make_bar(
                    date(2026, 1, 12),
                    high="96000",
                    low="93000",
                    close="95000",
                    currency="USDT",
                    provider=PROVIDER_BINANCE,
                    adjustment_mode=ADJUSTMENT_RAW,
                ),
            ],
            last_closed_date=date(2026, 1, 12),
        )
        self.assertEqual(crypto_mismatch.result, "UNKNOWN")
        self.assertEqual(crypto_mismatch.reason_code, "UNIT_MISMATCH")

        # US split in window invalidates outcome
        split_invalid = evaluate_outcome(
            market="US",
            horizon_days=7,
            seen_price=Decimal("100"),
            seen_price_currency="USD",
            occurred_at=occ,
            bars=[
                _make_bar(
                    date(2026, 1, 12),
                    high="105",
                    low="95",
                    close="103",
                    received_at=datetime(2026, 1, 13, 0, 0, tzinfo=timezone.utc),
                )
            ],
            last_closed_date=date(2026, 1, 12),
            split_events=[
                SplitEventData(
                    ex_date=date(2026, 1, 8),
                    numerator=Decimal("2"),
                    denominator=Decimal("1"),
                    ratio="2:1",
                    provider=PROVIDER_YAHOO,
                )
            ],
            split_status="OK",
        )
        self.assertEqual(split_invalid.result, "UNKNOWN")
        self.assertEqual(split_invalid.reason_code, "SPLIT_IN_WINDOW")

        split_status_unknown = evaluate_outcome(
            market="US",
            horizon_days=7,
            seen_price=Decimal("100"),
            seen_price_currency="USD",
            occurred_at=occ,
            bars=[_make_bar(date(2026, 1, 12), high="105", low="95", close="103")],
            last_closed_date=date(2026, 1, 12),
            split_status="FETCH_FAILED",
        )
        self.assertEqual(split_status_unknown.result, "UNKNOWN")
        self.assertEqual(split_status_unknown.reason_code, "SPLIT_STATUS_UNKNOWN")

        hk_outcome = evaluate_outcome(
            market="HK",
            horizon_days=7,
            seen_price=Decimal("300"),
            seen_price_currency="HKD",
            occurred_at=occ,
            bars=(),
            last_closed_date=None,
        )
        self.assertEqual(hk_outcome.result, "UNKNOWN")
        self.assertEqual(hk_outcome.reason_code, "UNSUPPORTED_MARKET")

        # Terminal and grace window helpers
        self.assertTrue(is_terminal_result("TOUCHED"))
        self.assertTrue(is_terminal_result("NOT_TOUCHED"))
        self.assertTrue(is_terminal_result("UP"))
        self.assertTrue(is_terminal_result("DOWN"))
        self.assertTrue(is_terminal_result("FLAT"))
        self.assertFalse(is_terminal_result("UNKNOWN"))
        self.assertFalse(should_stop_reevaluating(date(2026, 1, 13), date(2026, 1, 23)))
        self.assertTrue(should_stop_reevaluating(date(2026, 1, 13), date(2026, 1, 24)))


if __name__ == "__main__":
    unittest.main()
