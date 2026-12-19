"""Isolated PostgreSQL migration, triggers, concurrency, and pg_dump/pg_restore gate for PJ-006 slice 1."""
from __future__ import annotations

from concurrent.futures import ThreadPoolExecutor
from datetime import date, datetime, timezone
from decimal import Decimal
import os
from pathlib import Path
import re
import subprocess
import sys
import uuid

from fastapi import HTTPException
import pytest
from sqlalchemy import create_engine, inspect, text
from sqlalchemy.engine import Engine
from sqlalchemy.engine.url import URL, make_url
from sqlalchemy.exc import DBAPIError
from sqlalchemy.orm import sessionmaker

from decision_schemas import (
    ImpulseCreate,
    ImpulseReview,
    ImprovementChoice,
    ManualPriceCreate,
    ManualPriceRevision,
    ManualPriceWithdraw,
    SeenPrice,
    WeeklyCheckCreate,
    WeeklyCheckRestore,
    WeeklyCheckRevision,
    Withdraw,
)
from models import (
    AccountValuationSnapshot,
    AssetMaster,
    DecisionImpulse,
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
    TradeInstrumentType,
    TradingAccount,
    TradingPosition,
    TradingPositionSide,
    TradingPositionStatus,
    User,
    WeeklyCheck,
)
from services import decision_journal_service, decision_read_service

POSTGRES_URL_ENV = "JRN002_POSTGRES_URL"
REPO_ROOT = Path(__file__).resolve().parents[2]
DECISION_TABLES = (
    "decision_impulses",
    "decision_impulse_versions",
    "decision_impulse_trade_links",
    "decision_price_evaluations",
    "decision_manual_prices",
    "weekly_checks",
    "improvement_items",
    "improvement_item_versions",
    "weekly_check_versions",
)


def _database_url(base_url: URL, database_name: str) -> str:
    return base_url.set(database=database_name).render_as_string(hide_password=False)


def _run_alembic(database_url: str, *arguments: str) -> None:
    env = os.environ.copy()
    env["DATABASE_URL"] = database_url
    env["PYTHONPATH"] = str(REPO_ROOT / "backend")
    result = subprocess.run(
        [sys.executable, "-m", "alembic", "-c", "backend/alembic.ini", *arguments],
        cwd=REPO_ROOT,
        env=env,
        capture_output=True,
        text=True,
    )
    assert result.returncode == 0, (
        f"alembic {' '.join(arguments)} failed\nSTDOUT:\n{result.stdout}\nSTDERR:\n{result.stderr}"
    )


@pytest.fixture
def postgres_database():
    raw_url = os.getenv(POSTGRES_URL_ENV)
    if not raw_url:
        pytest.skip(f"{POSTGRES_URL_ENV} is required for PostgreSQL decision journal tests")
    base_url = make_url(raw_url)
    assert base_url.get_backend_name() == "postgresql"
    database_name = f"pj006_{uuid.uuid4().hex}"
    assert re.fullmatch(r"pj006_[0-9a-f]{32}", database_name)

    admin_engine = create_engine(
        base_url.render_as_string(hide_password=False),
        isolation_level="AUTOCOMMIT",
    )
    database_url = _database_url(base_url, database_name)
    database_engine: Engine | None = None
    try:
        with admin_engine.connect() as conn:
            conn.execute(text(f'CREATE DATABASE "{database_name}"'))
        database_engine = create_engine(database_url)
        yield database_engine, database_url
    finally:
        if database_engine is not None:
            database_engine.dispose()
        with admin_engine.connect() as conn:
            conn.execute(
                text(
                    "SELECT pg_terminate_backend(pid) FROM pg_stat_activity "
                    "WHERE datname = :database_name AND pid <> pg_backend_pid()"
                ),
                {"database_name": database_name},
            )
            conn.execute(text(f'DROP DATABASE IF EXISTS "{database_name}"'))
        admin_engine.dispose()


def test_pj006_postgresql_migration_triggers_concurrency_and_backup_restore(
    postgres_database: tuple[Engine, str],
    tmp_path: Path,
) -> None:
    engine, database_url = postgres_database

    # 1. Start from pre-PJ-006 revision g3b4c5d6e7f8 with existing trading/valuation/research data.
    _run_alembic(database_url, "upgrade", "g3b4c5d6e7f8")
    sessions = sessionmaker(bind=engine, autoflush=False, expire_on_commit=False)
    with sessions() as db:
        user = User(
            email="pg-decision@example.com",
            email_normalized="pg-decision@example.com",
            hashed_password="test",
            status="ACTIVE",
            is_active=True,
            role="user",
            timezone="America/New_York",
        )
        foreign = User(
            email="pg-foreign@example.com",
            email_normalized="pg-foreign@example.com",
            hashed_password="test",
            status="ACTIVE",
            is_active=True,
            role="user",
            timezone="UTC",
        )
        db.add_all([user, foreign])
        db.flush()
        account = TradingAccount(user_id=user.id, name="IBKR", broker="IBKR", currency="USD", is_active=True)
        db.add(account)
        db.flush()
        asset = AssetMaster(
            canonical_code="US:NVDA",
            display_symbol="NVDA",
            name="NVIDIA",
            asset_type="STOCK",
            quote_currency="USD",
            country_code="US",
            status="ACTIVE",
            metadata_json={"journal_identity_v1": {"market": "US"}},
        )
        db.add(asset)
        db.flush()
        inst = TradeInstrument(
            asset_id=asset.id,
            instrument_type=TradeInstrumentType.SPOT,
            display_name="NVDA",
            contract_symbol="NVDA",
            status="ACTIVE",
        )
        db.add(inst)
        db.flush()
        pos = TradingPosition(
            user_id=user.id,
            account_id=account.id,
            instrument_id=inst.id,
            status=TradingPositionStatus.OPEN,
            side=TradingPositionSide.LONG,
            opened_at=datetime(2026, 7, 20, 14, 0, tzinfo=timezone.utc),
            base_currency="USD",
            cost_basis_method="FIFO",
            quantity_opened=Decimal("5"),
            quantity_closed=Decimal("0"),
        )
        db.add(pos)
        db.flush()
        trade_ev = PositionEvent(
            user_id=user.id,
            position_id=pos.id,
            account_id=account.id,
            instrument_id=inst.id,
            event_type=PositionEventType.OPEN,
            event_time=datetime(2026, 7, 20, 14, 15, tzinfo=timezone.utc),
            sequence_no=1,
            quantity=Decimal("5"),
            price=Decimal("125.00"),
            currency="USD",
            input_source="MANUAL",
        )
        db.add(trade_ev)
        db.add(
            AccountValuationSnapshot(
                user_id=user.id,
                account_id=account.id,
                amount=Decimal("25000.00"),
                currency="USD",
                as_of=datetime(2026, 7, 20, 12, 0, tzinfo=timezone.utc),
                source="MANUAL",
                note="pre-migration",
                request_id="pg-pre",
            )
        )
        db.add(
            ResearchExecutionCheck(
                user_id=user.id,
                source_system="FINHUB",
                brief_id="2026-07-20-morning",
                brief_date="2026-07-20",
                subject_label="NVDA",
                excerpt="pre-migration check",
                execution_status="FOLLOWED",
                linked_position_public_ids=[],
                checked_at=datetime(2026, 7, 20, 16, 0, tzinfo=timezone.utc),
            )
        )
        db.add(JournalEntry(user_id=user.id, date=date(2026, 7, 20), content="pre-migration journal"))
        db.commit()
        user_id, foreign_id, trade_ev_public_id = user.id, foreign.id, trade_ev.public_id

    pre_counts = {}
    with engine.connect() as conn:
        for tbl in (
            "trading_positions",
            "position_events",
            "account_valuation_snapshots",
            "research_execution_checks",
            "journal_entries",
        ):
            pre_counts[tbl] = conn.execute(text(f"SELECT count(*) FROM {tbl}")).scalar_one()

    # 2. Upgrade to head (h4c5d6e7f8a9) and verify tables, triggers, and untouched existing tables.
    _run_alembic(database_url, "upgrade", "head")
    with engine.connect() as conn:
        assert conn.execute(text("SELECT version_num FROM alembic_version")).scalar_one() == "h4c5d6e7f8a9"
        for tbl, expected in pre_counts.items():
            assert conn.execute(text(f"SELECT count(*) FROM {tbl}")).scalar_one() == expected
        trigger_tables = {
            row[0]
            for row in conn.execute(
                text(
                    "SELECT c.relname FROM pg_trigger t "
                    "JOIN pg_class c ON t.tgrelid = c.oid "
                    "WHERE NOT t.tgisinternal AND t.tgname LIKE '%_append_only'"
                )
            ).all()
        }
        assert set(DECISION_TABLES) <= trigger_tables

    # 3. Write rich sample data & test PostgreSQL concurrency!
    now_w1 = datetime(2026, 7, 22, 16, 0, tzinfo=timezone.utc)

    # 3a. Concurrent duplicate first request with SAME Idempotency-Key -> serialized, identical response, 1 row.
    live_data = ImpulseCreate(
        contrarian_answer="WOULD_NOT_BUY",
        symbol="NVDA",
        market="US",
        intended_action="BUY",
        trigger_type="SURGE_CHASE",
        seen_price=SeenPrice(price=Decimal("125.12345678"), currency="USD", source="IBKR"),
    )

    def create_live_concurrent():
        with sessions() as db:
            return decision_journal_service.create_impulse(
                db,
                user=db.get(User, user_id),
                data=live_data,
                idempotency_key="pg-concurrent-live",
                request_id="pg-live",
                now=now_w1,
            )

    with ThreadPoolExecutor(max_workers=2) as pool:
        live_results = list(pool.map(lambda _: create_live_concurrent(), range(2)))
    assert live_results[0] == live_results[1]
    assert live_results[0]["occurred_at"] == live_results[0]["recorded_at"]

    with sessions() as db:
        assert db.query(DecisionImpulse).count() == 1
        user_obj = db.get(User, user_id)

        # Backfill impulse + review linking real trade + manual price chain + price evaluation + withdraw.
        bf = decision_journal_service.create_impulse(
            db,
            user=user_obj,
            data=ImpulseCreate(
                contrarian_answer="UNSURE",
                symbol="NVDA",
                market="US",
                intended_action="BUY",
                trigger_type="NEWS",
                backfill={"occurred_at": datetime(2026, 7, 20, 14, 0, tzinfo=timezone.utc), "reason": "after close"},
            ),
            idempotency_key="pg-bf-1",
            request_id="pg-bf-1",
            now=now_w1,
        )
        decision_journal_service.review_impulse(
            db,
            user=user_obj,
            impulse_public_id=bf["public_id"],
            data=ImpulseReview(
                expected_version=1,
                outcome="EXECUTED",
                position_event_public_ids=[trade_ev_public_id],
                judgement="RIGHT",
                review_note="Matched plan",
            ),
            idempotency_key="pg-bf-rev",
            request_id="pg-bf-rev",
            now=now_w1,
        )
        mp1 = decision_journal_service.create_manual_price(
            db,
            user=user_obj,
            impulse_public_id=bf["public_id"],
            data=ManualPriceCreate(
                kind="PRICE_OBSERVATION",
                observed_date=date(2026, 7, 22),
                price=Decimal("130.50000000"),
                currency="USD",
                source_note="Broker close",
            ),
            idempotency_key="pg-mp-1",
            request_id="pg-mp-1",
            now=now_w1,
        )
        bf_head = db.query(DecisionImpulse).filter_by(public_id=bf["public_id"]).one()
        db.add(
            DecisionPriceEvaluation(
                user_id=user_id,
                impulse_id=bf_head.id,
                impulse_version_no=1,
                kind="BETTER_PRICE",
                result="TOUCHED",
                reason_code="",
                algorithm="touch.v1",
                evaluation_snapshot={"result": "TOUCHED"},
                inputs_hash="pg-eval-hash",
                job_run_public_id="pg-job-1",
            )
        )
        db.commit()

        # Weekly check week 1 + week 2 so we can test concurrent improvement REPLACE!
        wk1 = decision_journal_service.create_weekly_check(
            db,
            user=user_obj,
            data=WeeklyCheckCreate(
                week_start=date(2026, 7, 20),
                mode="FULL",
                went_well="Good",
                recurring_issue="None",
                improvement=ImprovementChoice(action="REPLACE", text="Initial rule"),
            ),
            idempotency_key="pg-wk-1",
            request_id="pg-wk-1",
            now=now_w1,
        )
        now_w2 = datetime(2026, 7, 29, 16, 0, tzinfo=timezone.utc)
        wk2 = decision_journal_service.create_weekly_check(
            db,
            user=user_obj,
            data=WeeklyCheckCreate(
                week_start=date(2026, 7, 27),
                mode="FULL",
                went_well="Good 2",
                recurring_issue="None",
                improvement=ImprovementChoice(action="KEEP"),
            ),
            idempotency_key="pg-wk-2",
            request_id="pg-wk-2",
            now=now_w2,
        )
        wk1_pub, wk2_pub, mp1_pub = wk1["public_id"], wk2["public_id"], mp1["public_id"]

    # 3b. Concurrent manual price revision on the SAME target -> 1 succeeds, 1 gets 409 DECISION_VERSION_CONFLICT!
    def race_manual_price(idx: int):
        with sessions() as db:
            try:
                return (
                    "ok",
                    decision_journal_service.revise_manual_price(
                        db,
                        user=db.get(User, user_id),
                        manual_price_public_id=mp1_pub,
                        data=ManualPriceRevision(
                            kind="PRICE_OBSERVATION",
                            observed_date=date(2026, 7, 22),
                            price=Decimal(f"13{idx}.00"),
                            currency="USD",
                            source_note=f"Race {idx}",
                            reason=f"Concurrent fix {idx}",
                        ),
                        idempotency_key=f"pg-mp-race-{idx}",
                        request_id=f"pg-mp-race-{idx}",
                        now=now_w1,
                    ),
                )
            except HTTPException as exc:
                return ("err", exc.status_code, exc.detail["code"])

    with ThreadPoolExecutor(max_workers=2) as pool:
        mp_race = list(pool.map(race_manual_price, (1, 2)))
    statuses = sorted(item[0] for item in mp_race)
    assert statuses == ["err", "ok"], mp_race
    err_item = next(item for item in mp_race if item[0] == "err")
    assert err_item[1] == 409 and err_item[2] == "DECISION_VERSION_CONFLICT"

    # 3c. Concurrent improvement REPLACE across two distinct weekly checks -> strictly 1 ACTIVE improvement remains!
    def concurrent_replace(args):
        wk_pub, idx = args
        with sessions() as db:
            return decision_journal_service.revise_weekly_check(
                db,
                user=db.get(User, user_id),
                weekly_check_public_id=wk_pub,
                data=WeeklyCheckRevision(
                    expected_version=1,
                    mode="FULL",
                    went_well=f"Updated {idx}",
                    recurring_issue="None",
                    improvement=ImprovementChoice(action="REPLACE", text=f"Concurrent Rule {idx}"),
                    reason=f"Concurrent replace {idx}",
                ),
                idempotency_key=f"pg-conc-replace-{idx}",
                request_id=f"pg-conc-replace-{idx}",
                now=now_w2,
            )

    with ThreadPoolExecutor(max_workers=2) as pool:
        replace_results = list(pool.map(concurrent_replace, ((wk1_pub, 1), (wk2_pub, 2))))
    assert len(replace_results) == 2

    with sessions() as db:
        listed = decision_read_service.list_improvements(db, user_id=user_id)
        active_items = [item for item in listed.history if item.current.status == "ACTIVE"]
        assert len(active_items) == 1
        assert listed.active is not None
        assert listed.active.public_id == active_items[0].public_id

        # Withdraw + restore weekly check 1 to populate every table/state before backup.
        decision_journal_service.withdraw_weekly_check(
            db,
            user=db.get(User, user_id),
            weekly_check_public_id=wk1_pub,
            data=Withdraw(expected_version=2, reason="PG test withdraw"),
            idempotency_key="pg-wk1-wd",
            request_id="pg-wk1-wd",
            now=now_w2,
        )
        decision_journal_service.restore_weekly_check(
            db,
            user=db.get(User, user_id),
            weekly_check_public_id=wk1_pub,
            data=WeeklyCheckRestore(expected_version=3, reason="PG test restore"),
            idempotency_key="pg-wk1-restore",
            request_id="pg-wk1-restore",
            now=now_w2,
        )
        export_before = decision_read_service.get_decision_export(
            db,
            user=db.get(User, user_id),
            now=now_w2,
        )

    # 4. Assert PG triggers block raw UPDATE and DELETE on ALL 9 tables, and composite owner FK blocks cross-owner write!
    for table in DECISION_TABLES:
        for sql in (f"UPDATE {table} SET id = id", f"DELETE FROM {table}"):
            with pytest.raises(DBAPIError, match="append-only"):
                with engine.begin() as conn:
                    conn.execute(text(sql))

    with sessions() as db:
        imp_id_val = db.query(DecisionImpulse.id).first()[0]
    with pytest.raises(DBAPIError, match="fk_decision_impulse_versions_head_owner"):
        with engine.begin() as conn:
            conn.execute(
                text(
                    "INSERT INTO decision_impulse_versions "
                    "(public_id, impulse_id, user_id, version_no, change_kind, reason, symbol, market, "
                    "intended_action, trigger_type, cooldown_until, status, request_id) "
                    "VALUES ('bad-fk-ver', :impulse_id, :foreign_id, 99, 'CREATE', '', 'NVDA', 'US', "
                    "'BUY', 'NEWS', now(), 'OPEN', 'probe')"
                ),
                {"impulse_id": imp_id_val, "foreign_id": foreign_id},
            )

    # 5. pg_dump -Fc -> drop schema -> pg_restore -> verify alembic head, triggers, sha256, replay, and triggers still active!
    dump_path = tmp_path / "decisions.dump"
    pg_url = make_url(database_url).set(drivername="postgresql").render_as_string(hide_password=False)
    subprocess.run(
        ["pg_dump", "--dbname", pg_url, "--format=custom", "--file", str(dump_path)],
        check=True,
        capture_output=True,
        text=True,
    )
    with engine.begin() as conn:
        conn.execute(text("DROP SCHEMA public CASCADE; CREATE SCHEMA public"))
    subprocess.run(
        ["pg_restore", "--dbname", pg_url, "--no-owner", "--exit-on-error", str(dump_path)],
        check=True,
        capture_output=True,
        text=True,
    )

    with engine.connect() as conn:
        assert conn.execute(text("SELECT version_num FROM alembic_version")).scalar_one() == "h4c5d6e7f8a9"
        for tbl, expected in pre_counts.items():
            assert conn.execute(text(f"SELECT count(*) FROM {tbl}")).scalar_one() == expected

    with sessions() as db:
        export_after = decision_read_service.get_decision_export(
            db,
            user=db.get(User, user_id),
            now=now_w2,
        )
        assert export_after.sha256 == export_before.sha256
        assert export_after.counts == export_before.counts

        # Idempotency replay still works after restore!
        replay = decision_journal_service.create_impulse(
            db,
            user=db.get(User, user_id),
            data=live_data,
            idempotency_key="pg-concurrent-live",
            request_id="after-restore",
            now=now_w1,
        )
        assert replay == live_results[0]

    for table in DECISION_TABLES:
        with pytest.raises(DBAPIError, match="append-only"):
            with engine.begin() as conn:
                conn.execute(text(f"DELETE FROM {table}"))

    # 6. Downgrade drops all 9 tables and function; re-upgrade restores them.
    _run_alembic(database_url, "downgrade", "g3b4c5d6e7f8")
    remaining_tables = set(inspect(engine).get_table_names())
    for table in DECISION_TABLES:
        assert table not in remaining_tables
    with engine.connect() as conn:
        fn_count = conn.execute(
            text("SELECT count(*) FROM pg_proc WHERE proname = 'reject_decision_mutation'")
        ).scalar_one()
        assert fn_count == 0

    _run_alembic(database_url, "upgrade", "head")
    restored_tables = set(inspect(engine).get_table_names())
    assert set(DECISION_TABLES) <= restored_tables
