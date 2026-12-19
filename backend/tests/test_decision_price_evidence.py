from __future__ import annotations

from datetime import date, datetime, timedelta, timezone
from decimal import Decimal
import json
import os
from pathlib import Path
import tempfile
import unittest
from unittest.mock import patch

from fastapi import HTTPException
from fastapi.testclient import TestClient
import httpx
from sqlalchemy import create_engine
from sqlalchemy.orm import sessionmaker

from database import Base, get_db
from main import create_app
from models import (
    AccountLedgerEntry,
    AccountValuationSnapshot,
    AssetMaster,
    DecisionImpulse,
    DecisionImpulseVersion,
    DecisionPriceEvaluation,
    FeatureFlag,
    IdempotencyKey,
    JobDefinition,
    JobRun,
    JobRunStatus,
    JournalEntry,
    MarketDataWatermark,
    PositionEvent,
    PriceBarDaily,
    ResearchExecutionCheck,
    TradeInstrument,
    TradingPosition,
    User,
)
from release_profile import (
    DeploymentCapabilityPolicy,
    ReleaseProfile,
    RuntimeCapability,
)
from services.auth_service import get_current_user
from services.capability_service import capability_rollout_flag_key
from services.decision_price.clients import (
    ADJUSTMENT_RAW,
    ADJUSTMENT_SPLIT_ADJ,
    FinnhubCircuitBreaker,
    PROVIDER_BINANCE,
    PROVIDER_FINNHUB,
    PROVIDER_YAHOO,
)
from services.decision_price.credentials import (
    reset_finnhub_key_provider,
    set_finnhub_key_provider,
)
from services.decision_price.jobs import (
    DAILY_BACKFILL_IDEMPOTENCY_SCOPE,
    DAILY_BACKFILL_JOB_KEY,
    DECISION_PRICE_QUEUE,
    WATERMARK_DATA_TYPE,
    ensure_backfill_definition,
    maybe_enqueue_daily_backfill,
    run_daily_backfill_job,
)
from services.derived_refresh_handlers import build_default_job_handlers
from services.instrument_identity_service import (
    InstrumentIdentity,
    get_or_create_journal_instrument,
)
from services.job_service import claim_next_due_job, run_next_due_job


FIXTURE_DIR = Path(__file__).resolve().parent / "fixtures" / "decision_price"


def _load_fixture(name: str):
    return json.loads((FIXTURE_DIR / name).read_text(encoding="utf-8"))


def _yahoo_chart_payload(
    *,
    symbol: str,
    bars: list[tuple[date, float, float, float, float]],
    currency: str = "USD",
    splits: dict[str, dict] | None = None,
) -> dict:
    timestamps: list[int] = []
    opens: list[float] = []
    highs: list[float] = []
    lows: list[float] = []
    closes: list[float] = []
    volumes: list[int] = []
    for day, o, h, l, c in bars:
        # 14:30 UTC (09:30 EST)
        ts = int(datetime(day.year, day.month, day.day, 14, 30, tzinfo=timezone.utc).timestamp())
        timestamps.append(ts)
        opens.append(o)
        highs.append(h)
        lows.append(l)
        closes.append(c)
        volumes.append(1_000_000)

    result_obj: dict = {
        "meta": {
            "currency": currency,
            "symbol": symbol,
            "exchangeTimezoneName": "America/New_York",
        },
        "timestamp": timestamps,
        "indicators": {
            "quote": [
                {
                    "open": opens,
                    "high": highs,
                    "low": lows,
                    "close": closes,
                    "volume": volumes,
                }
            ],
            "adjclose": [{"adjclose": closes}],
        },
    }
    if splits is not None:
        result_obj["events"] = {"splits": splits}
    return {"chart": {"result": [result_obj], "error": None}}


def _binance_klines_payload(bars: list[tuple[date, str, str, str, str]]) -> list[list]:
    rows = []
    for day, o, h, l, c in bars:
        open_ms = int(datetime(day.year, day.month, day.day, 0, 0, tzinfo=timezone.utc).timestamp() * 1000)
        close_ms = open_ms + 86_399_999
        rows.append([open_ms, o, h, l, c, "1000.0", close_ms, "0", 10, "0", "0", "0"])
    return rows


class DecisionPriceEvidenceIntegrationTests(unittest.TestCase):
    def setUp(self):
        self.temp_dir = tempfile.TemporaryDirectory()
        self.db_path = os.path.join(self.temp_dir.name, "decision-price.db")
        self.engine = create_engine(
            f"sqlite:///{self.db_path}",
            connect_args={"check_same_thread": False},
        )
        self.SessionLocal = sessionmaker(
            autocommit=False,
            autoflush=False,
            bind=self.engine,
            expire_on_commit=False,
        )
        Base.metadata.create_all(bind=self.engine)
        self.db = self.SessionLocal()

        self.owner = User(
            email="owner-dpe@example.com",
            email_normalized="owner-dpe@example.com",
            hashed_password="hashed",
            public_id="owner-dpe-public-id",
            status="ACTIVE",
            is_active=True,
            role="user",
            timezone="America/New_York",
        )
        self.foreign = User(
            email="foreign-dpe@example.com",
            email_normalized="foreign-dpe@example.com",
            hashed_password="hashed",
            public_id="foreign-dpe-public-id",
            status="ACTIVE",
            is_active=True,
            role="user",
            timezone="America/New_York",
        )
        self.db.add_all([self.owner, self.foreign])
        self.db.commit()
        self.db.refresh(self.owner)
        self.db.refresh(self.foreign)

    def tearDown(self):
        reset_finnhub_key_provider()
        self.db.close()
        self.engine.dispose()
        self.temp_dir.cleanup()

    def _enable_capability_flag(
        self,
        *,
        enabled: bool = True,
        expires_at: datetime | None = None,
    ) -> FeatureFlag:
        key = capability_rollout_flag_key(RuntimeCapability.DECISION_PRICE_EVIDENCE)
        row = self.db.query(FeatureFlag).filter(FeatureFlag.key == key).first()
        if row is None:
            row = FeatureFlag(
                key=key,
                enabled=enabled,
                actor_targets=[],
                rollout_percentage=None,
                expires_at=expires_at,
            )
            self.db.add(row)
        else:
            row.enabled = enabled
            row.actor_targets = []
            row.rollout_percentage = None
            row.expires_at = expires_at
        self.db.commit()
        return row

    def _allowlist_policy(self, *caps: RuntimeCapability):
        return patch(
            "release_profile.STATIC_DEPLOYMENT_CAPABILITY_POLICY",
            DeploymentCapabilityPolicy(frozenset(caps)),
        )

    def _build_client(self, actor: User | None = None) -> tuple[TestClient, object]:
        app = create_app(ReleaseProfile.JOURNAL_BASELINE)

        def override_get_db():
            session = self.SessionLocal()
            try:
                yield session
            finally:
                session.close()

        selected_user = actor or self.owner

        async def override_user():
            return selected_user

        app.dependency_overrides[get_db] = override_get_db
        app.dependency_overrides[get_current_user] = override_user
        return TestClient(app, raise_server_exceptions=False), app

    def _seed_impulse(
        self,
        *,
        user: User | None = None,
        symbol: str = "AAPL",
        market: str = "US",
        intended_action: str = "BUY",
        seen_price: Decimal | None = Decimal("190.00"),
        seen_price_currency: str | None = "USD",
        occurred_at: datetime = datetime(2026, 1, 5, 15, 0, tzinfo=timezone.utc),
        cooldown_hours: int = 24,
        status: str = "OPEN",
        public_id: str | None = None,
    ) -> tuple[DecisionImpulse, DecisionImpulseVersion]:
        owner = user or self.owner
        head = DecisionImpulse(
            user_id=owner.id,
            entry_mode="BACKFILL",
            occurred_at=occurred_at,
            backfill_reason="test seed",
            contrarian_answer="WOULD_NOT_BUY",
            request_id="seed-req",
        )
        if public_id is not None:
            head.public_id = public_id
        self.db.add(head)
        self.db.flush()

        ver = DecisionImpulseVersion(
            impulse_id=head.id,
            user_id=owner.id,
            version_no=1,
            change_kind="CREATE",
            reason="",
            symbol=symbol.upper(),
            market=market,
            intended_action=intended_action,
            trigger_type="SURGE_CHASE",
            seen_price=seen_price,
            seen_price_currency=seen_price_currency if seen_price is not None else None,
            seen_price_source="seed-broker" if seen_price is not None else "",
            cooldown_until=occurred_at + timedelta(hours=cooldown_hours),
            status=status,
            request_id="seed-req",
        )
        self.db.add(ver)
        self.db.commit()
        self.db.refresh(head)
        self.db.refresh(ver)
        return head, ver

    def _create_dummy_job_run(self, now: datetime) -> JobRun:
        defn = ensure_backfill_definition(self.db)
        run = JobRun(
            user_id=None,
            job_definition_id=defn.id,
            status=JobRunStatus.RUNNING,
            queue_name=DECISION_PRICE_QUEUE,
            max_attempts=1,
            started_at=now,
            payload={"ny_date": now.date().isoformat()},
        )
        self.db.add(run)
        self.db.flush()
        return run

    def test_capability_gating_blocks_api_producer_queue_and_handler_without_writes(self):
        head, _ = self._seed_impulse(public_id="gated-impulse-1")
        after_cutoff = datetime(2026, 1, 14, 23, 35, tzinfo=timezone.utc)  # 18:35 EST

        # Case 1: allowlist empty -> 404 FEATURE_DISABLED, producer no-op, definition raises 404
        with self._allowlist_policy():
            client, _app = self._build_client()
            try:
                resp = client.get(f"/api/decision-price-evidence/impulses/{head.public_id}")
                self.assertEqual(resp.status_code, 404)
                self.assertEqual(resp.json()["error"]["code"], "FEATURE_DISABLED")
                self.assertEqual(resp.json()["detail"]["capability"], "DECISION_PRICE_EVIDENCE")
            finally:
                client.close()

            self.assertIsNone(maybe_enqueue_daily_backfill(self.db, after_cutoff))
            with self.assertRaises(HTTPException) as raised:
                ensure_backfill_definition(self.db)
            self.assertEqual(raised.exception.status_code, 404)
            self.assertEqual(raised.exception.detail["code"], "FEATURE_DISABLED")
            self.assertEqual(sorted(build_default_job_handlers(self.db)), ["derived.timeline.refresh"])

        # Case 2: allowlist includes DECISION_PRICE_EVIDENCE, flag OFF or EXPIRED
        for flag_enabled, expires_at in (
            (False, None),
            (True, datetime(2020, 1, 1, tzinfo=timezone.utc)),
        ):
            self._enable_capability_flag(enabled=flag_enabled, expires_at=expires_at)
            with self._allowlist_policy(RuntimeCapability.DECISION_PRICE_EVIDENCE):
                client, app = self._build_client()
                try:
                    resp = client.get(f"/api/decision-price-evidence/impulses/{head.public_id}")
                    self.assertEqual(resp.status_code, 404)
                    self.assertEqual(resp.json()["error"]["code"], "FEATURE_DISABLED")
                    self.assertFalse(
                        any(p.startswith("/api/decision-price-evidence") for p in app.openapi()["paths"])
                    )
                finally:
                    client.close()
                self.assertIsNone(maybe_enqueue_daily_backfill(self.db, after_cutoff))
                self.assertEqual(sorted(build_default_job_handlers(self.db)), ["derived.timeline.refresh"])

        self.assertEqual(self.db.query(JobDefinition).count(), 0)
        self.assertEqual(self.db.query(JobRun).count(), 0)
        self.assertEqual(self.db.query(IdempotencyKey).count(), 0)

    def test_producer_deduplicates_per_ny_day_across_all_job_statuses_and_no_retry_on_failure(self):
        self._enable_capability_flag(enabled=True)
        with self._allowlist_policy(RuntimeCapability.DECISION_PRICE_EVIDENCE):
            before_cutoff = datetime(2026, 1, 14, 23, 29, tzinfo=timezone.utc)  # 18:29 EST
            self.assertIsNone(maybe_enqueue_daily_backfill(self.db, before_cutoff))
            self.assertEqual(self.db.query(JobRun).count(), 0)
            self.assertEqual(self.db.query(IdempotencyKey).count(), 0)

            day1_after = datetime(2026, 1, 14, 23, 35, tzinfo=timezone.utc)  # 18:35 EST
            first_run = maybe_enqueue_daily_backfill(self.db, day1_after)
            self.assertIsNotNone(first_run)
            assert first_run is not None
            self.assertEqual(first_run.queue_name, DECISION_PRICE_QUEUE)
            self.assertEqual(first_run.max_attempts, 1)
            self.db.commit()

            # Check system-owned IdempotencyKey linkage
            idem = (
                self.db.query(IdempotencyKey)
                .filter(
                    IdempotencyKey.user_id.is_(None),
                    IdempotencyKey.scope == DAILY_BACKFILL_IDEMPOTENCY_SCOPE,
                    IdempotencyKey.key == "2026-01-14",
                )
                .one()
            )
            self.assertEqual(idem.job_run_id, first_run.id)
            self.assertIsNone(idem.expires_at)

            # While QUEUED: duplicate call returns None
            self.assertIsNone(maybe_enqueue_daily_backfill(self.db, day1_after + timedelta(minutes=5)))

            # Simulate worker failure -> max_attempts=1 => FAILED (not RETRYING)
            def failing_handler(_job_run):
                raise RuntimeError("simulated backfill crash")

            failed_run = run_next_due_job(
                self.db,
                queue_name=DECISION_PRICE_QUEUE,
                worker_id="w-1",
                handlers={DAILY_BACKFILL_JOB_KEY: failing_handler},
                now=day1_after + timedelta(minutes=1),
            )
            self.assertIsNotNone(failed_run)
            assert failed_run is not None
            self.assertEqual(failed_run.status, JobRunStatus.FAILED)
            self.assertIsNone(failed_run.next_run_at)
            self.db.commit()

            # Even after FAILED on same NY day: still NOT re-enqueued
            self.assertIsNone(maybe_enqueue_daily_backfill(self.db, day1_after + timedelta(hours=2)))
            self.assertEqual(self.db.query(JobRun).count(), 1)

            # Next NY day after 18:30 EST -> enqueues new run and succeeds
            day2_after = datetime(2026, 1, 15, 23, 35, tzinfo=timezone.utc)
            second_run = maybe_enqueue_daily_backfill(self.db, day2_after)
            self.assertIsNotNone(second_run)
            self.db.commit()
            succeeded = run_next_due_job(
                self.db,
                queue_name=DECISION_PRICE_QUEUE,
                worker_id="w-1",
                handlers={DAILY_BACKFILL_JOB_KEY: lambda _jr: {"ok": True}},
                now=day2_after + timedelta(minutes=1),
            )
            assert succeeded is not None
            self.assertEqual(succeeded.status, JobRunStatus.SUCCEEDED)
            self.db.commit()

            # After SUCCEEDED on same NY day: still NOT re-enqueued
            self.assertIsNone(maybe_enqueue_daily_backfill(self.db, day2_after + timedelta(hours=1)))
            self.assertEqual(self.db.query(JobRun).count(), 2)

            # When flag turns off, claim_next_due_job refuses to claim decision_price queue
            day3_after = datetime(2026, 1, 16, 23, 35, tzinfo=timezone.utc)
            third_run = maybe_enqueue_daily_backfill(self.db, day3_after)
            self.assertIsNotNone(third_run)
            self.db.commit()
            self._enable_capability_flag(enabled=False)
            self.assertIsNone(
                claim_next_due_job(
                    self.db,
                    queue_name=DECISION_PRICE_QUEUE,
                    worker_id="w-1",
                    now=day3_after + timedelta(minutes=1),
                )
            )

    def test_end_to_end_us_and_crypto_backfill_evaluations_and_finnhub_403_fallback(self):
        self._enable_capability_flag(enabled=True)
        occ = datetime(2026, 1, 5, 15, 0, tzinfo=timezone.utc)
        now = datetime(2026, 1, 14, 23, 40, tzinfo=timezone.utc)  # 2026-01-14 18:40 EST

        # 1. AAPL BUY seen 190 USD -> Finnhub 403 -> Yahoo fallback -> TOUCHED on 2026-01-06 (low 190.0) & OUTCOME_7D UP
        aapl_head, _ = self._seed_impulse(
            symbol="AAPL",
            market="US",
            intended_action="BUY",
            seen_price=Decimal("190.00"),
            seen_price_currency="USD",
            occurred_at=occ,
            status="ABANDONED",
            public_id="imp-aapl",
        )
        # 2. MSFT BUY seen 100 USD -> skips Finnhub (breaker open!) -> Yahoo bars all >= 150 -> NOT_TOUCHED (complete closed window)
        msft_head, _ = self._seed_impulse(
            symbol="MSFT",
            market="US",
            intended_action="BUY",
            seen_price=Decimal("100.00"),
            seen_price_currency="USD",
            occurred_at=occ,
            public_id="imp-msft",
        )
        # 3. NVDA BUY seen 400 USD -> Yahoo has 4:1 split on 2026-01-08 -> UNKNOWN(SPLIT_IN_WINDOW)
        nvda_head, _ = self._seed_impulse(
            symbol="NVDA",
            market="US",
            intended_action="BUY",
            seen_price=Decimal("400.00"),
            seen_price_currency="USD",
            occurred_at=occ,
            public_id="imp-nvda",
        )
        # 4. BTC BUY seen 92000 USD (unit mismatch!) -> Binance USDT -> UNKNOWN(UNIT_MISMATCH)
        btc_usd_head, _ = self._seed_impulse(
            symbol="BTC",
            market="CRYPTO",
            intended_action="BUY",
            seen_price=Decimal("92000.00"),
            seen_price_currency="USD",
            occurred_at=occ,
            public_id="imp-btc-usd",
        )
        # 5. BTC BUY seen 92000 USDT -> Binance USDT -> TOUCHED on 2026-01-06 (low 91800) & OUTCOME_7D UP
        btc_usdt_head, _ = self._seed_impulse(
            symbol="BTC",
            market="CRYPTO",
            intended_action="BUY",
            seen_price=Decimal("92000.00"),
            seen_price_currency="USDT",
            occurred_at=occ,
            public_id="imp-btc-usdt",
        )
        # 6. HK impulse -> zero network calls, UNKNOWN(UNSUPPORTED_MARKET)
        hk_head, _ = self._seed_impulse(
            symbol="0700.HK",
            market="HK",
            intended_action="BUY",
            seen_price=Decimal("350.00"),
            seen_price_currency="HKD",
            occurred_at=occ,
            public_id="imp-hk",
        )

        finnhub_403 = _load_fixture("finnhub_forbidden_403.json")
        yahoo_aapl = _load_fixture("yahoo_aapl_ok.json")
        yahoo_nvda = _load_fixture("yahoo_nvda_split.json")
        binance_btc = _load_fixture("binance_btcusdt_ok.json")
        yahoo_msft = _yahoo_chart_payload(
            symbol="MSFT",
            bars=[
                (date(2026, 1, 2), 160, 165, 155, 162),
                (date(2026, 1, 5), 162, 168, 158, 164),
                (date(2026, 1, 6), 164, 170, 160, 166),
                (date(2026, 1, 7), 166, 172, 162, 168),
                (date(2026, 1, 8), 168, 174, 164, 170),
                (date(2026, 1, 9), 170, 176, 166, 172),
                (date(2026, 1, 12), 172, 178, 168, 174),
                (date(2026, 1, 13), 174, 180, 170, 176),
                (date(2026, 1, 14), 176, 182, 172, 178),
            ],
        )

        finnhub_calls = 0
        requested_hosts: list[tuple[str, str]] = []

        def mock_handler(request: httpx.Request) -> httpx.Response:
            nonlocal finnhub_calls
            requested_hosts.append((request.url.host, request.url.path))
            if request.url.host == "finnhub.io":
                finnhub_calls += 1
                return httpx.Response(403, json=finnhub_403)
            if request.url.host == "query1.finance.yahoo.com":
                if "AAPL" in request.url.path:
                    return httpx.Response(200, json=yahoo_aapl)
                if "MSFT" in request.url.path:
                    return httpx.Response(200, json=yahoo_msft)
                if "NVDA" in request.url.path:
                    return httpx.Response(200, json=yahoo_nvda)
            if request.url.host == "api.binance.com":
                return httpx.Response(200, json=binance_btc)
            raise AssertionError(f"Unexpected request: {request.url}")

        set_finnhub_key_provider(lambda _db: "free-tier-key")
        breaker = FinnhubCircuitBreaker()

        with self._allowlist_policy(RuntimeCapability.DECISION_PRICE_EVIDENCE):
            job_run = self._create_dummy_job_run(now)
            with httpx.Client(transport=httpx.MockTransport(mock_handler)) as http_client:
                summary = run_daily_backfill_job(
                    self.db,
                    job_run,
                    now=now,
                    http_client=http_client,
                    circuit_breaker=breaker,
                )
            self.db.commit()

        # Finnhub was called ONCE (AAPL 403 tripped same-NY-day circuit breaker; MSFT & NVDA skipped Finnhub!)
        self.assertEqual(finnhub_calls, 1)
        self.assertFalse(any("0700" in path for _host, path in requested_hosts))
        self.assertGreater(summary["evaluations_written"], 0)
        self.assertGreater(summary["bars_written"], 0)

        # All persisted providers are strictly lowercase dpe_*
        stored_providers = {
            row[0] for row in self.db.query(PriceBarDaily.provider).distinct().all()
        }
        self.assertEqual(stored_providers, {PROVIDER_YAHOO, PROVIDER_BINANCE})

        # Verify evaluations by impulse
        def latest_eval(impulse_id: int, kind: str) -> DecisionPriceEvaluation:
            row = (
                self.db.query(DecisionPriceEvaluation)
                .filter(
                    DecisionPriceEvaluation.impulse_id == impulse_id,
                    DecisionPriceEvaluation.kind == kind,
                )
                .order_by(DecisionPriceEvaluation.id.desc())
                .first()
            )
            assert row is not None, f"missing {kind} for impulse {impulse_id}"
            return row

        aapl_bp = latest_eval(aapl_head.id, "BETTER_PRICE")
        self.assertEqual(aapl_bp.result, "TOUCHED")
        self.assertEqual(aapl_bp.evaluation_snapshot["touched_date"], "2026-01-06")
        self.assertEqual(aapl_bp.evaluation_snapshot["touched_provider"], PROVIDER_YAHOO)
        aapl_7d = latest_eval(aapl_head.id, "OUTCOME_7D")
        self.assertEqual(aapl_7d.result, "UP")  # 193.5 vs 190
        aapl_30d = latest_eval(aapl_head.id, "OUTCOME_30D")
        self.assertEqual(aapl_30d.result, "UNKNOWN")
        self.assertEqual(aapl_30d.reason_code, "INCOMPLETE")  # 30d target not yet closed

        msft_bp = latest_eval(msft_head.id, "BETTER_PRICE")
        self.assertEqual(msft_bp.result, "NOT_TOUCHED")

        nvda_bp = latest_eval(nvda_head.id, "BETTER_PRICE")
        self.assertEqual(nvda_bp.result, "UNKNOWN")
        self.assertEqual(nvda_bp.reason_code, "SPLIT_IN_WINDOW")

        btc_usd_bp = latest_eval(btc_usd_head.id, "BETTER_PRICE")
        self.assertEqual(btc_usd_bp.result, "UNKNOWN")
        self.assertEqual(btc_usd_bp.reason_code, "UNIT_MISMATCH")

        btc_usdt_bp = latest_eval(btc_usdt_head.id, "BETTER_PRICE")
        self.assertEqual(btc_usdt_bp.result, "TOUCHED")
        self.assertEqual(btc_usdt_bp.evaluation_snapshot["touched_provider"], PROVIDER_BINANCE)

        hk_bp = latest_eval(hk_head.id, "BETTER_PRICE")
        self.assertEqual(hk_bp.result, "UNKNOWN")
        self.assertEqual(hk_bp.reason_code, "UNSUPPORTED_MARKET")

        # Re-running with identical inputs does NOT duplicate evaluation rows
        eval_count_before = self.db.query(DecisionPriceEvaluation).count()
        with self._allowlist_policy(RuntimeCapability.DECISION_PRICE_EVIDENCE):
            job_run_2 = self._create_dummy_job_run(now)
            with httpx.Client(transport=httpx.MockTransport(mock_handler)) as http_client:
                summary_2 = run_daily_backfill_job(
                    self.db,
                    job_run_2,
                    now=now,
                    http_client=http_client,
                    circuit_breaker=breaker,
                )
            self.db.commit()
        self.assertEqual(summary_2["evaluations_written"], 0)
        self.assertEqual(self.db.query(DecisionPriceEvaluation).count(), eval_count_before)

        # User revises AAPL seen_price to v2 -> terminal BETTER_PRICE & OUTCOME_7D MUST NOT recompute!
        v2 = DecisionImpulseVersion(
            impulse_id=aapl_head.id,
            user_id=self.owner.id,
            version_no=2,
            change_kind="REVISE",
            reason="fix typo",
            symbol="AAPL",
            market="US",
            intended_action="BUY",
            trigger_type="SURGE_CHASE",
            seen_price=Decimal("50.00"),
            seen_price_currency="USD",
            seen_price_source="revised",
            cooldown_until=occ + timedelta(hours=24),
            status="ABANDONED",
            request_id="rev-req",
        )
        self.db.add(v2)
        self.db.commit()
        with self._allowlist_policy(RuntimeCapability.DECISION_PRICE_EVIDENCE):
            job_run_3 = self._create_dummy_job_run(now)
            with httpx.Client(transport=httpx.MockTransport(mock_handler)) as http_client:
                run_daily_backfill_job(
                    self.db,
                    job_run_3,
                    now=now,
                    http_client=http_client,
                    circuit_breaker=breaker,
                )
            self.db.commit()
        self.assertEqual(latest_eval(aapl_head.id, "BETTER_PRICE").impulse_version_no, 1)
        self.assertEqual(latest_eval(aapl_head.id, "BETTER_PRICE").result, "TOUCHED")
        self.assertEqual(latest_eval(aapl_head.id, "OUTCOME_7D").impulse_version_no, 1)
        # Non-terminal OUTCOME_30D sees v2
        self.assertEqual(latest_eval(aapl_head.id, "OUTCOME_30D").impulse_version_no, 2)

    def test_credential_provider_503_split_status_unknown_and_provider_error_vs_empty(self):
        self._enable_capability_flag(enabled=True)
        occ = datetime(2026, 1, 5, 15, 0, tzinfo=timezone.utc)
        now = datetime(2026, 1, 14, 23, 40, tzinfo=timezone.utc)

        us_head, _ = self._seed_impulse(
            symbol="AAPL",
            market="US",
            seen_price=Decimal("190.00"),
            seen_price_currency="USD",
            occurred_at=occ,
            public_id="imp-cred-503",
        )
        bad_coin_head, _ = self._seed_impulse(
            symbol="BADCOIN",
            market="CRYPTO",
            seen_price=Decimal("100.00"),
            seen_price_currency="USDT",
            occurred_at=occ,
            public_id="imp-badcoin",
        )
        empty_coin_head, _ = self._seed_impulse(
            symbol="EMPTYCOIN",
            market="CRYPTO",
            seen_price=Decimal("100.00"),
            seen_price_currency="USDT",
            occurred_at=occ,
            public_id="imp-emptycoin",
        )

        # Credential provider raises HTTPException(503) -> treated as no key, error recorded in watermark
        def failing_key_provider(_db):
            raise HTTPException(status_code=503, detail="vault secret=do-not-leak")

        set_finnhub_key_provider(failing_key_provider)

        binance_err = _load_fixture("binance_error_400.json")
        yahoo_aapl = _load_fixture("yahoo_aapl_ok.json")

        def mock_handler(request: httpx.Request) -> httpx.Response:
            if request.url.host == "finnhub.io":
                raise AssertionError("Finnhub must not be called when credential provider raises 503")
            if request.url.host == "query1.finance.yahoo.com":
                return httpx.Response(200, json=yahoo_aapl)
            if request.url.host == "api.binance.com":
                if request.url.params.get("symbol") == "BADCOINUSDT":
                    return httpx.Response(400, json=binance_err)
                return httpx.Response(200, json=[])
            raise AssertionError(f"Unexpected request: {request.url}")

        with self._allowlist_policy(RuntimeCapability.DECISION_PRICE_EVIDENCE):
            job_run = self._create_dummy_job_run(now)
            with httpx.Client(transport=httpx.MockTransport(mock_handler)) as http_client:
                run_daily_backfill_job(self.db, job_run, now=now, http_client=http_client)
            self.db.commit()

        # AAPL fell back to Yahoo and succeeded, while Finnhub watermark recorded sanitized 503 error
        aapl_asset = (
            self.db.query(AssetMaster)
            .filter(AssetMaster.canonical_code == "DPE1:US:AAPL")
            .one()
        )
        fh_wm = (
            self.db.query(MarketDataWatermark)
            .filter(
                MarketDataWatermark.asset_id == aapl_asset.id,
                MarketDataWatermark.data_type == WATERMARK_DATA_TYPE,
                MarketDataWatermark.provider == PROVIDER_FINNHUB,
            )
            .one()
        )
        self.assertEqual(fh_wm.last_error, "CREDENTIAL_PROVIDER_HTTP_503")
        self.assertNotIn("do-not-leak", fh_wm.last_error or "")

        aapl_eval = (
            self.db.query(DecisionPriceEvaluation)
            .filter(
                DecisionPriceEvaluation.impulse_id == us_head.id,
                DecisionPriceEvaluation.kind == "BETTER_PRICE",
            )
            .one()
        )
        self.assertEqual(aapl_eval.result, "TOUCHED")

        # Binance HTTP 400 vs empty [] have distinct watermark last_error and write zero bars
        bad_asset = (
            self.db.query(AssetMaster)
            .filter(AssetMaster.canonical_code == "DPE1:CRYPTO:BADCOINUSDT")
            .one()
        )
        empty_asset = (
            self.db.query(AssetMaster)
            .filter(AssetMaster.canonical_code == "DPE1:CRYPTO:EMPTYCOINUSDT")
            .one()
        )
        bad_wm = (
            self.db.query(MarketDataWatermark)
            .filter(
                MarketDataWatermark.asset_id == bad_asset.id,
                MarketDataWatermark.provider == PROVIDER_BINANCE,
            )
            .one()
        )
        empty_wm = (
            self.db.query(MarketDataWatermark)
            .filter(
                MarketDataWatermark.asset_id == empty_asset.id,
                MarketDataWatermark.provider == PROVIDER_BINANCE,
            )
            .one()
        )
        self.assertEqual(bad_wm.last_error, "HTTP_ERROR:BINANCE_HTTP_400")
        self.assertEqual(empty_wm.last_error, "EMPTY:BINANCE_EMPTY_BARS")
        self.assertEqual(
            self.db.query(PriceBarDaily).filter(PriceBarDaily.asset_id.in_([bad_asset.id, empty_asset.id])).count(),
            0,
        )

        # Now test Finnhub OK + Yahoo split fetch HTTP 503 -> SPLIT_STATUS_UNKNOWN
        set_finnhub_key_provider(lambda _db: "paid-key")
        tsla_head, _ = self._seed_impulse(
            symbol="TSLA",
            market="US",
            seen_price=Decimal("190.00"),
            seen_price_currency="USD",
            occurred_at=occ,
            public_id="imp-split-unknown",
        )
        finnhub_ok = _load_fixture("finnhub_aapl_ok.json")

        def split_fail_handler(request: httpx.Request) -> httpx.Response:
            if request.url.host == "finnhub.io":
                return httpx.Response(200, json=finnhub_ok)
            if request.url.host == "query1.finance.yahoo.com":
                return httpx.Response(503, text="yahoo split down")
            return httpx.Response(200, json=[])

        with self._allowlist_policy(RuntimeCapability.DECISION_PRICE_EVIDENCE):
            job_run_2 = self._create_dummy_job_run(now)
            with httpx.Client(transport=httpx.MockTransport(split_fail_handler)) as http_client:
                run_daily_backfill_job(
                    self.db,
                    job_run_2,
                    now=now,
                    http_client=http_client,
                    circuit_breaker=FinnhubCircuitBreaker(),
                )
            self.db.commit()

        tsla_eval = (
            self.db.query(DecisionPriceEvaluation)
            .filter(
                DecisionPriceEvaluation.impulse_id == tsla_head.id,
                DecisionPriceEvaluation.kind == "BETTER_PRICE",
            )
            .order_by(DecisionPriceEvaluation.id.desc())
            .first()
        )
        assert tsla_eval is not None
        self.assertEqual(tsla_eval.result, "UNKNOWN")
        self.assertEqual(tsla_eval.reason_code, "SPLIT_STATUS_UNKNOWN")

    def test_missing_only_bar_upsert_never_overwrites_existing_bars_and_handles_720h_cooldown(self):
        self._enable_capability_flag(enabled=True)
        occ = datetime(2026, 1, 5, 15, 0, tzinfo=timezone.utc)
        now_day1 = datetime(2026, 1, 7, 23, 40, tzinfo=timezone.utc)
        now_day2 = datetime(2026, 2, 12, 23, 40, tzinfo=timezone.utc)

        # 720h cooldown (30d -> 2026-02-04; d1 = 2026-02-11)
        head, _ = self._seed_impulse(
            symbol="SOL",
            market="CRYPTO",
            intended_action="BUY",
            seen_price=Decimal("50.00"),
            seen_price_currency="USDT",
            occurred_at=occ,
            cooldown_hours=720,
            public_id="imp-720h",
        )

        # Pre-seed an existing bar for 2026-01-06 with sentinel close 123.4567
        asset = AssetMaster(
            canonical_code="DPE1:CRYPTO:SOLUSDT",
            display_symbol="SOLUSDT",
            name="SOLUSDT",
            asset_type="PRICE_REFERENCE",
            quote_currency="USDT",
            status="ACTIVE",
            metadata_json={"decision_price_reference": {"market": "CRYPTO", "provider_symbol": "SOLUSDT"}},
        )
        self.db.add(asset)
        self.db.flush()
        sentinel_received = datetime(2026, 1, 7, 1, 0, tzinfo=timezone.utc)
        self.db.add(
            PriceBarDaily(
                asset_id=asset.id,
                trading_date=date(2026, 1, 6),
                provider=PROVIDER_BINANCE,
                adjustment_mode=ADJUSTMENT_RAW,
                open_price=Decimal("120"),
                high_price=Decimal("130"),
                low_price=Decimal("110"),
                close_price=Decimal("123.4567"),
                currency="USDT",
                received_at=sentinel_received,
                quality_status="GOOD",
            )
        )
        self.db.commit()

        # Mock Binance returning DIFFERENT close (999) for 2026-01-06 plus full 720h window through 2026-02-11
        all_days = [date(2026, 1, 4) + timedelta(days=i) for i in range(40)]  # through 2026-02-12
        binance_bars = [
            (
                d,
                "900" if d == date(2026, 1, 6) else "120",
                "950" if d == date(2026, 1, 6) else "130",
                "850" if d == date(2026, 1, 6) else ("49.00" if d == date(2026, 2, 9) else "110"),
                "999" if d == date(2026, 1, 6) else "125",
            )
            for d in all_days
        ]
        payload = _binance_klines_payload(binance_bars)

        with self._allowlist_policy(RuntimeCapability.DECISION_PRICE_EVIDENCE):
            # Day 1: window not closed, not touched -> UNKNOWN(INCOMPLETE)
            jr1 = self._create_dummy_job_run(now_day1)
            with httpx.Client(transport=httpx.MockTransport(lambda _r: httpx.Response(200, json=payload))) as hc:
                run_daily_backfill_job(self.db, jr1, now=now_day1, http_client=hc)
            self.db.commit()

            # Existing 2026-01-06 bar MUST NOT be overwritten!
            bar_jan6 = (
                self.db.query(PriceBarDaily)
                .filter(
                    PriceBarDaily.asset_id == asset.id,
                    PriceBarDaily.trading_date == date(2026, 1, 6),
                )
                .one()
            )
            self.assertEqual(Decimal(bar_jan6.close_price), Decimal("123.4567"))

            # Day 2 (after 720h cooldown + 5 days): 2026-02-09 low=49.00 touches seen_price=50.00!
            jr2 = self._create_dummy_job_run(now_day2)
            with httpx.Client(transport=httpx.MockTransport(lambda _r: httpx.Response(200, json=payload))) as hc:
                run_daily_backfill_job(self.db, jr2, now=now_day2, http_client=hc)
            self.db.commit()

            bp = (
                self.db.query(DecisionPriceEvaluation)
                .filter(
                    DecisionPriceEvaluation.impulse_id == head.id,
                    DecisionPriceEvaluation.kind == "BETTER_PRICE",
                )
                .order_by(DecisionPriceEvaluation.id.desc())
                .first()
            )
            assert bp is not None
            self.assertEqual(bp.result, "TOUCHED")
            self.assertEqual(bp.evaluation_snapshot["touched_date"], "2026-02-09")
            self.assertEqual(bp.evaluation_snapshot["d1"], "2026-02-09")

    def test_api_read_zero_network_owner_boundaries_user_confirmation_and_no_financial_side_effects(self):
        self._enable_capability_flag(enabled=True)
        occ = datetime(2026, 1, 5, 15, 0, tzinfo=timezone.utc)
        now = datetime(2026, 1, 14, 23, 40, tzinfo=timezone.utc)

        owner_head, _ = self._seed_impulse(
            user=self.owner,
            symbol="AAPL",
            market="US",
            seen_price=Decimal("190.00"),
            seen_price_currency="USD",
            occurred_at=occ,
            status="ABANDONED",
            public_id="owner-imp-dpe",
        )
        foreign_head, _ = self._seed_impulse(
            user=self.foreign,
            symbol="AAPL",
            market="US",
            seen_price=Decimal("190.00"),
            seen_price_currency="USD",
            occurred_at=occ,
            public_id="foreign-imp-dpe",
        )

        financial_models = (
            TradingPosition,
            PositionEvent,
            AccountLedgerEntry,
            AccountValuationSnapshot,
            JournalEntry,
            ResearchExecutionCheck,
            TradeInstrument,
        )
        counts_before = {m: self.db.query(m).count() for m in financial_models}

        yahoo_aapl = _load_fixture("yahoo_aapl_ok.json")
        with self._allowlist_policy(RuntimeCapability.DECISION_PRICE_EVIDENCE):
            job_run = self._create_dummy_job_run(now)
            with httpx.Client(transport=httpx.MockTransport(lambda _r: httpx.Response(200, json=yahoo_aapl))) as hc:
                run_daily_backfill_job(self.db, job_run, now=now, http_client=hc)
            self.db.commit()

            # Financial tables + TradeInstrument untouched by backfill!
            self.assertEqual(
                {m: self.db.query(m).count() for m in financial_models},
                counts_before,
            )

            # Read endpoint makes ZERO network calls and returns latest, history, watermark
            owner_client, _ = self._build_client(self.owner)
            foreign_client, _ = self._build_client(self.foreign)
            try:
                with (
                    patch(
                        "services.decision_price.clients._get_response",
                        side_effect=AssertionError("read path must not issue network requests"),
                    ),
                    patch(
                        "httpx.HTTPTransport.handle_request",
                        side_effect=AssertionError("read path must not issue network requests"),
                    ),
                ):
                    resp = owner_client.get(f"/api/decision-price-evidence/impulses/{owner_head.public_id}")
                    self.assertEqual(resp.status_code, 200, resp.text)
                    body = resp.json()
                    self.assertEqual(body["impulse_public_id"], owner_head.public_id)
                    self.assertEqual(body["latest"]["BETTER_PRICE"]["result"], "TOUCHED")
                    self.assertEqual(body["latest"]["OUTCOME_7D"]["result"], "UP")
                    self.assertEqual(len(body["history"]["BETTER_PRICE"]), 1)
                    self.assertIsNotNone(body["last_success_at"])
                    self.assertIsNone(body["last_error"])
                    self.assertEqual(body["watermark"]["provider"], PROVIDER_YAHOO)

                    # Two-user swapped owner boundary probe: 404 DECISION_NOT_FOUND with zero leaks
                    for client, foreign_id in (
                        (owner_client, foreign_head.public_id),
                        (foreign_client, owner_head.public_id),
                    ):
                        denied = client.get(f"/api/decision-price-evidence/impulses/{foreign_id}")
                        self.assertEqual(denied.status_code, 404, denied.text)
                        self.assertEqual(denied.json()["error"]["code"], "DECISION_NOT_FOUND")
                        self.assertNotIn(foreign_id, denied.text)

                    # User TOUCH_CONFIRMATION links to latest system BETTER_PRICE evaluation without overwriting it
                    confirm_resp = owner_client.post(
                        f"/api/decisions/impulses/{owner_head.public_id}/manual-prices",
                        headers={"Idempotency-Key": "confirm-touch-1"},
                        json={
                            "kind": "TOUCH_CONFIRMATION",
                            "observed_date": "2026-01-06",
                            "currency": "USD",
                            "touch_result": "TOUCHED",
                            "source_note": "checked broker chart",
                        },
                    )
                    self.assertEqual(confirm_resp.status_code, 201, confirm_resp.text)
                    self.assertEqual(
                        confirm_resp.json()["evaluation_public_id"],
                        body["latest"]["BETTER_PRICE"]["public_id"],
                    )

                    # Export includes evaluations offline
                    export_resp = owner_client.get("/api/decisions/export")
                    self.assertEqual(export_resp.status_code, 200, export_resp.text)
                    export_evals = export_resp.json()["price_evaluations"]
                    self.assertGreaterEqual(len(export_evals), 3)
                    self.assertTrue(all(ev["impulse_public_id"] == owner_head.public_id for ev in export_evals))

                    # Timeline home has NO price evidence fields
                    timeline_resp = owner_client.get("/api/timeline/home")
                    self.assertEqual(timeline_resp.status_code, 200, timeline_resp.text)
                    timeline_text = timeline_resp.text
                    for forbidden_token in (
                        "price_evaluations",
                        "BETTER_PRICE",
                        "OUTCOME_7D",
                        "dpe_yahoo",
                        "decision_price",
                    ):
                        self.assertNotIn(forbidden_token, timeline_text)
            finally:
                owner_client.close()
                foreign_client.close()

        self.db.expire_all()
        self.assertEqual(
            {m: self.db.query(m).count() for m in financial_models},
            counts_before,
        )

        # DPE1:US:AAPL exists, yet get_or_create_journal_instrument still resolves to JRN1: cleanly!
        dpe_asset = (
            self.db.query(AssetMaster)
            .filter(AssetMaster.canonical_code == "DPE1:US:AAPL")
            .one()
        )
        self.assertEqual(dpe_asset.asset_type, "PRICE_REFERENCE")
        journal_instrument = get_or_create_journal_instrument(
            self.db,
            identity=InstrumentIdentity(
                asset_type="STOCK",
                market="US",
                exchange_code="NASDAQ",
                normalized_symbol="AAPL",
                instrument_type="SPOT",
                quote_currency="USD",
            ),
        )
        self.assertNotEqual(journal_instrument.asset_id, dpe_asset.id)
        self.assertTrue(journal_instrument.asset.canonical_code.startswith("JRN1:"))

    def test_worker_pipeline_default_handlers_incomplete_day_and_mirror_integration(self):
        self._enable_capability_flag(enabled=True)
        occ = datetime(2026, 1, 5, 15, 0, tzinfo=timezone.utc)
        now = datetime(2026, 1, 14, 23, 40, tzinfo=timezone.utc)

        # Abandoned impulse with Yahoo missing Thu 2026-01-08 -> BETTER_PRICE UNKNOWN(INCOMPLETE), OUTCOME_7D UP
        head, _ = self._seed_impulse(
            symbol="GOOG",
            market="US",
            intended_action="BUY",
            seen_price=Decimal("100.00"),
            seen_price_currency="USD",
            occurred_at=occ,
            status="ABANDONED",
            public_id="imp-goog-worker",
        )
        yahoo_missing_thu = _yahoo_chart_payload(
            symbol="GOOG",
            bars=[
                (date(2026, 1, 2), 110, 115, 105, 112),
                (date(2026, 1, 5), 112, 116, 106, 114),
                (date(2026, 1, 6), 114, 118, 108, 115),
                (date(2026, 1, 7), 115, 119, 109, 116),
                # 2026-01-08 intentionally missing (e.g. unexpected closure / data gap)
                (date(2026, 1, 9), 116, 120, 110, 118),
                (date(2026, 1, 12), 118, 122, 112, 120),
                (date(2026, 1, 13), 120, 124, 114, 121),
                (date(2026, 1, 14), 121, 125, 115, 122),
            ],
        )

        with self._allowlist_policy(RuntimeCapability.DECISION_PRICE_EVIDENCE):
            enqueued = maybe_enqueue_daily_backfill(self.db, now)
            self.assertIsNotNone(enqueued)
            self.db.commit()

            handlers = build_default_job_handlers(self.db)
            self.assertIn(DAILY_BACKFILL_JOB_KEY, handlers)

            with patch(
                "services.decision_price.clients._get_response",
                side_effect=lambda **_kw: httpx.Response(200, json=yahoo_missing_thu),
            ):
                ran = run_next_due_job(
                    self.db,
                    queue_name=DECISION_PRICE_QUEUE,
                    worker_id="w-pipeline",
                    handlers=handlers,
                    now=now + timedelta(seconds=10),
                )
            self.db.commit()
            assert ran is not None
            self.assertEqual(ran.status, JobRunStatus.SUCCEEDED)

            bp = (
                self.db.query(DecisionPriceEvaluation)
                .filter(
                    DecisionPriceEvaluation.impulse_id == head.id,
                    DecisionPriceEvaluation.kind == "BETTER_PRICE",
                )
                .one()
            )
            self.assertEqual(bp.result, "UNKNOWN")
            self.assertEqual(bp.reason_code, "INCOMPLETE")
            self.assertEqual(bp.evaluation_snapshot["missing_sessions"], ["2026-01-08"])

            # Mirror shows system OUTCOME_7D when capability enabled
            client, _ = self._build_client(self.owner)
            try:
                mirror_on = client.get("/api/decisions/mirror?symbol=GOOG&market=US")
                self.assertEqual(mirror_on.status_code, 200, mirror_on.text)
                outcomes = mirror_on.json()["price_outcomes"]
                self.assertIsNotNone(outcomes)
                out_7d = next(item for item in outcomes if item["days"] == 7)
                self.assertEqual(out_7d["up"], 1)
                self.assertEqual(out_7d["manual_count"], 0)
            finally:
                client.close()

            # Turning off flag causes guarded handler to raise 404 FEATURE_DISABLED
            self._enable_capability_flag(enabled=False)
            with self.assertRaises(HTTPException) as raised:
                handlers[DAILY_BACKFILL_JOB_KEY](ran)
            self.assertEqual(raised.exception.status_code, 404)
            self.assertEqual(raised.exception.detail["code"], "FEATURE_DISABLED")

    def test_partial_cached_us_bars_still_detects_early_split_in_window(self):
        self._enable_capability_flag(enabled=True)
        occ = datetime(2026, 1, 5, 15, 0, tzinfo=timezone.utc)
        now = datetime(2026, 1, 14, 23, 40, tzinfo=timezone.utc)

        head, _ = self._seed_impulse(
            symbol="NVDA",
            market="US",
            intended_action="BUY",
            seen_price=Decimal("400.00"),
            seen_price_currency="USD",
            occurred_at=occ,
            public_id="imp-nvda-partial-cache",
        )

        # Pre-cache early bars through 2026-01-09 so missing_dates starts at 2026-01-12
        asset = AssetMaster(
            canonical_code="DPE1:US:NVDA",
            display_symbol="NVDA",
            name="NVDA",
            asset_type="PRICE_REFERENCE",
            quote_currency="USD",
            status="ACTIVE",
            metadata_json={"decision_price_reference": {"market": "US", "provider_symbol": "NVDA"}},
        )
        self.db.add(asset)
        self.db.flush()
        cached_received = datetime(2026, 1, 10, 0, 0, tzinfo=timezone.utc)
        for day in (
            date(2026, 1, 2),
            date(2026, 1, 5),
            date(2026, 1, 6),
            date(2026, 1, 7),
            date(2026, 1, 8),
            date(2026, 1, 9),
        ):
            self.db.add(
                PriceBarDaily(
                    asset_id=asset.id,
                    trading_date=day,
                    provider=PROVIDER_YAHOO,
                    adjustment_mode=ADJUSTMENT_SPLIT_ADJ,
                    open_price=Decimal("100"),
                    high_price=Decimal("105"),
                    low_price=Decimal("95"),
                    close_price=Decimal("101"),
                    currency="USD",
                    received_at=cached_received,
                    quality_status="GOOD",
                )
            )
        self.db.commit()

        yahoo_split = _load_fixture("yahoo_nvda_split.json")
        yahoo_no_split = _load_fixture("yahoo_aapl_ok.json")
        split_ts = int(datetime(2026, 1, 8, 14, 30, tzinfo=timezone.utc).timestamp())
        seen_period1: list[int] = []

        def range_aware_yahoo(request: httpx.Request) -> httpx.Response:
            p1 = int(request.url.params["period1"])
            seen_period1.append(p1)
            # Mimic real Yahoo: only emit the 2026-01-08 split if period1 <= 2026-01-08
            if p1 <= split_ts:
                return httpx.Response(200, json=yahoo_split)
            return httpx.Response(200, json=yahoo_no_split)

        with self._allowlist_policy(RuntimeCapability.DECISION_PRICE_EVIDENCE):
            jr = self._create_dummy_job_run(now)
            with httpx.Client(transport=httpx.MockTransport(range_aware_yahoo)) as hc:
                run_daily_backfill_job(self.db, jr, now=now, http_client=hc)
            self.db.commit()

        self.assertTrue(seen_period1)
        self.assertLessEqual(seen_period1[0], int(datetime(2026, 1, 2, 0, 0, tzinfo=timezone.utc).timestamp()))

        # Existing cached bar 2026-01-06 was not overwritten, and early split on 2026-01-08 forced SPLIT_IN_WINDOW
        bp = (
            self.db.query(DecisionPriceEvaluation)
            .filter(
                DecisionPriceEvaluation.impulse_id == head.id,
                DecisionPriceEvaluation.kind == "BETTER_PRICE",
            )
            .order_by(DecisionPriceEvaluation.id.desc())
            .first()
        )
        out_7d = (
            self.db.query(DecisionPriceEvaluation)
            .filter(
                DecisionPriceEvaluation.impulse_id == head.id,
                DecisionPriceEvaluation.kind == "OUTCOME_7D",
            )
            .order_by(DecisionPriceEvaluation.id.desc())
            .first()
        )
        assert bp is not None and out_7d is not None
        self.assertEqual(bp.result, "UNKNOWN")
        self.assertEqual(bp.reason_code, "SPLIT_IN_WINDOW")
        self.assertEqual(out_7d.result, "UNKNOWN")
        self.assertEqual(out_7d.reason_code, "SPLIT_IN_WINDOW")

    def test_yahoo_split_recovery_clears_stale_watermark_error_in_both_paths(self):
        self._enable_capability_flag(enabled=True)
        occ = datetime(2026, 1, 5, 15, 0, tzinfo=timezone.utc)
        day1_now = datetime(2026, 1, 13, 23, 40, tzinfo=timezone.utc)
        day2_now = datetime(2026, 1, 14, 23, 40, tzinfo=timezone.utc)

        head, _ = self._seed_impulse(
            symbol="AAPL",
            market="US",
            intended_action="BUY",
            seen_price=Decimal("190.00"),
            seen_price_currency="USD",
            occurred_at=occ,
            public_id="imp-split-recovery",
        )
        finnhub_ok = _load_fixture("finnhub_aapl_ok.json")
        # Include 2026-01-02 so after Run 1 all bars through 2026-01-13 are cached
        finnhub_with_jan2 = {
            "s": "ok",
            "t": [int(datetime(2026, 1, 2, 0, 0, tzinfo=timezone.utc).timestamp()), *finnhub_ok["t"]],
            "o": [189.0, *finnhub_ok["o"]],
            "h": [192.0, *finnhub_ok["h"]],
            "l": [187.0, *finnhub_ok["l"]],
            "c": [190.0, *finnhub_ok["c"]],
            "v": [35000000, *finnhub_ok["v"]],
        }
        yahoo_ok = _load_fixture("yahoo_aapl_ok.json")

        set_finnhub_key_provider(lambda _db: "paid-key")

        # Run 1 (day1): Finnhub OK + Yahoo split 503 -> dpe_yahoo watermark records last_error, API surfaces it
        def day1_handler(request: httpx.Request) -> httpx.Response:
            if request.url.host == "finnhub.io":
                return httpx.Response(200, json=finnhub_with_jan2)
            return httpx.Response(503, text="yahoo split down")

        with self._allowlist_policy(RuntimeCapability.DECISION_PRICE_EVIDENCE):
            jr1 = self._create_dummy_job_run(day1_now)
            with httpx.Client(transport=httpx.MockTransport(day1_handler)) as hc:
                run_daily_backfill_job(
                    self.db,
                    jr1,
                    now=day1_now,
                    http_client=hc,
                    circuit_breaker=FinnhubCircuitBreaker(),
                )
            self.db.commit()

            client, _ = self._build_client(self.owner)
            try:
                resp1 = client.get(f"/api/decision-price-evidence/impulses/{head.public_id}")
                self.assertEqual(resp1.status_code, 200, resp1.text)
                self.assertEqual(resp1.json()["last_error"], "HTTP_ERROR:YAHOO_HTTP_503")
                self.assertIsNotNone(resp1.json()["last_success_at"])
                self.assertEqual(resp1.json()["latest"]["BETTER_PRICE"]["reason_code"], "SPLIT_STATUS_UNKNOWN")

                # Run 2 (same day1, all bars already cached -> strictly hits `else:` branch calling fetch_yahoo_split_events):
                # Yahoo recovers -> stale dpe_yahoo last_error is cleared and evaluation succeeds!
                def recover_else_branch(request: httpx.Request) -> httpx.Response:
                    if request.url.host == "finnhub.io":
                        raise AssertionError("all bars are cached; else branch must not call Finnhub")
                    return httpx.Response(200, json=yahoo_ok)

                jr2 = self._create_dummy_job_run(day1_now)
                with httpx.Client(transport=httpx.MockTransport(recover_else_branch)) as hc:
                    run_daily_backfill_job(
                        self.db,
                        jr2,
                        now=day1_now,
                        http_client=hc,
                        circuit_breaker=FinnhubCircuitBreaker(),
                    )
                self.db.commit()

                resp2 = client.get(f"/api/decision-price-evidence/impulses/{head.public_id}")
                self.assertEqual(resp2.status_code, 200, resp2.text)
                self.assertIsNone(resp2.json()["last_error"])
                self.assertIsNotNone(resp2.json()["last_success_at"])
                self.assertEqual(resp2.json()["latest"]["BETTER_PRICE"]["result"], "TOUCHED")

                # Also verify the if-missing_dates Finnhub-OK + Yahoo-split-OK branch clears a stale Yahoo error
                # while preserving prior Yahoo last_success_at / coverage.
                asset = (
                    self.db.query(AssetMaster)
                    .filter(AssetMaster.canonical_code == "DPE1:US:AAPL")
                    .one()
                )
                prior_success = datetime(2026, 1, 12, 23, 40, tzinfo=timezone.utc)
                y_wm = (
                    self.db.query(MarketDataWatermark)
                    .filter(
                        MarketDataWatermark.asset_id == asset.id,
                        MarketDataWatermark.data_type == WATERMARK_DATA_TYPE,
                        MarketDataWatermark.provider == PROVIDER_YAHOO,
                    )
                    .one()
                )
                y_wm.last_success_at = prior_success
                y_wm.covered_from = date(2026, 1, 5)
                y_wm.covered_to = date(2026, 1, 12)
                y_wm.last_error = "HTTP_ERROR:YAHOO_HTTP_503"
                self.db.commit()

                # Run 3 (day2): 2026-01-14 is missing (OUTCOME_30D still pending), so if-missing_dates calls Finnhub + Yahoo splits
                jr3 = self._create_dummy_job_run(day2_now)
                day2_finnhub = {
                    "s": "ok",
                    "t": [int(datetime(2026, 1, 14, 0, 0, tzinfo=timezone.utc).timestamp())],
                    "o": [194.0],
                    "h": [197.0],
                    "l": [193.0],
                    "c": [196.0],
                    "v": [30000000],
                }
                day2_hosts: list[str] = []

                def day2_recover(request: httpx.Request) -> httpx.Response:
                    day2_hosts.append(request.url.host)
                    if request.url.host == "finnhub.io":
                        return httpx.Response(200, json=day2_finnhub)
                    return httpx.Response(200, json=yahoo_ok)

                with httpx.Client(transport=httpx.MockTransport(day2_recover)) as hc:
                    run_daily_backfill_job(
                        self.db,
                        jr3,
                        now=day2_now,
                        http_client=hc,
                        circuit_breaker=FinnhubCircuitBreaker(),
                    )
                self.db.commit()
                self.assertEqual(day2_hosts, ["finnhub.io", "query1.finance.yahoo.com"])
                self.db.refresh(y_wm)
                self.assertIsNone(y_wm.last_error)
                self.assertEqual(y_wm.covered_from, date(2026, 1, 5))
                self.assertEqual(y_wm.covered_to, date(2026, 1, 12))
                self.assertEqual(y_wm.last_success_at.replace(tzinfo=timezone.utc), prior_success)
                resp3 = client.get(f"/api/decision-price-evidence/impulses/{head.public_id}")
                self.assertEqual(resp3.status_code, 200, resp3.text)
                self.assertIsNone(resp3.json()["last_error"])
            finally:
                client.close()


if __name__ == "__main__":
    unittest.main()
