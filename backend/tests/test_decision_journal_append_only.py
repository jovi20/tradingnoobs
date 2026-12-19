"""Append-only three-layer defense tests: before_flush, do_orm_execute, and SQLite triggers."""
from __future__ import annotations

from datetime import date, datetime, timezone
from decimal import Decimal
import os
from pathlib import Path
import sqlite3
import subprocess
import sys

import pytest
from sqlalchemy import create_engine, delete, text, update
from sqlalchemy.orm import sessionmaker

from database import Base
from models import (
    DecisionImpulse,
    DecisionImpulseTradeLink,
    DecisionImpulseVersion,
    DecisionManualPrice,
    DecisionPriceEvaluation,
    ImprovementItem,
    ImprovementItemVersion,
    User,
    WeeklyCheck,
    WeeklyCheckVersion,
)

REPO_ROOT = Path(__file__).resolve().parents[2]
ALL_DECISION_TABLES = (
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


def _seed_all_nine_tables(db):
    user = User(
        email="append@example.com",
        email_normalized="append@example.com",
        hashed_password="test",
        status="ACTIVE",
        is_active=True,
        role="user",
        timezone="UTC",
    )
    db.add(user)
    db.flush()

    imp = DecisionImpulse(
        user_id=user.id,
        entry_mode="LIVE",
        backfill_reason="",
        contrarian_answer="UNSURE",
        request_id="req-1",
    )
    db.add(imp)
    db.flush()

    imp_v = DecisionImpulseVersion(
        impulse_id=imp.id,
        user_id=user.id,
        version_no=1,
        change_kind="CREATE",
        reason="",
        symbol="AAPL",
        market="US",
        intended_action="BUY",
        trigger_type="NEWS",
        cooldown_until=datetime(2026, 7, 25, 0, 0, tzinfo=timezone.utc),
        status="OPEN",
        request_id="req-1",
    )
    db.add(imp_v)
    db.flush()

    link = DecisionImpulseTradeLink(
        impulse_version_id=imp_v.id,
        user_id=user.id,
        position_event_public_id="ev-pub-1",
        trading_position_public_id="pos-pub-1",
        account_public_id="acct-pub-1",
        event_type_at_link="OPEN",
        event_time_at_link=datetime(2026, 7, 24, 10, 0, tzinfo=timezone.utc),
    )
    ev = DecisionPriceEvaluation(
        user_id=user.id,
        impulse_id=imp.id,
        impulse_version_no=1,
        kind="BETTER_PRICE",
        result="TOUCHED",
        reason_code="",
        algorithm="touch.v1",
        evaluation_snapshot={"result": "TOUCHED"},
        inputs_hash="hash-1",
        job_run_public_id="job-1",
    )
    db.add_all([link, ev])
    db.flush()

    mp = DecisionManualPrice(
        user_id=user.id,
        impulse_id=imp.id,
        kind="PRICE_OBSERVATION",
        observed_date=date(2026, 7, 24),
        price=Decimal("100.00"),
        currency="USD",
        touch_result=None,
        evaluation_id=None,
        source_note="Broker",
        revision_of_id=None,
        reason="",
        withdrawn=False,
        request_id="req-1",
    )
    wk = WeeklyCheck(
        user_id=user.id,
        week_start=date(2026, 7, 20),
        timezone="UTC",
        starts_at=datetime(2026, 7, 20, 0, 0, tzinfo=timezone.utc),
        ends_at=datetime(2026, 7, 27, 0, 0, tzinfo=timezone.utc),
        request_id="req-1",
    )
    db.add_all([mp, wk])
    db.flush()

    impr = ImprovementItem(
        user_id=user.id,
        origin_weekly_check_id=wk.id,
        request_id="req-1",
    )
    db.add(impr)
    db.flush()

    impr_v = ImprovementItemVersion(
        improvement_item_id=impr.id,
        user_id=user.id,
        version_no=1,
        change_kind="CREATE",
        status="ACTIVE",
        text="Wait 24 hours",
        reason="",
        superseded_by_id=None,
        request_id="req-1",
    )
    wk_v = WeeklyCheckVersion(
        weekly_check_id=wk.id,
        user_id=user.id,
        version_no=1,
        change_kind="CREATE",
        reason="",
        status="COMPLETED",
        completion_mode="FULL",
        went_well="Good",
        recurring_issue="None",
        improvement_id=impr.id,
        summary_snapshot={"trade_count": 0},
        request_id="req-1",
    )
    db.add_all([impr_v, wk_v])
    db.commit()
    return [imp, imp_v, link, ev, mp, wk, impr, impr_v, wk_v]


def test_orm_before_flush_and_do_orm_execute_block_mutations_on_all_9_models(tmp_path):
    engine = create_engine(f"sqlite:///{tmp_path / 'orm_guards.db'}")
    Base.metadata.create_all(engine)
    sessions = sessionmaker(bind=engine, autoflush=False)

    with sessions() as db:
        rows = _seed_all_nine_tables(db)
        mutations = (
            (DecisionImpulse, "request_id", "mutated"),
            (DecisionImpulseVersion, "symbol", "MSFT"),
            (DecisionImpulseTradeLink, "event_type_at_link", "CLOSE"),
            (DecisionPriceEvaluation, "reason_code", "MUTATED"),
            (DecisionManualPrice, "source_note", "mutated"),
            (WeeklyCheck, "timezone", "Asia/Shanghai"),
            (ImprovementItem, "request_id", "mutated"),
            (ImprovementItemVersion, "text", "mutated"),
            (WeeklyCheckVersion, "went_well", "mutated"),
        )
        # Layer 1: before_flush rejects single-row UPDATE and DELETE on every model.
        for row, (model, attr, val) in zip(rows, mutations):
            fresh = db.get(model, row.id)
            setattr(fresh, attr, val)
            with pytest.raises(ValueError, match="append-only"):
                db.flush()
            db.rollback()

            fresh = db.get(model, row.id)
            db.delete(fresh)
            with pytest.raises(ValueError, match="append-only"):
                db.flush()
            db.rollback()

        # Layer 2: do_orm_execute rejects query.update/delete AND core update()/delete() on every model.
        for model, attr, val in mutations:
            with pytest.raises(ValueError, match="append-only"):
                db.query(model).update({attr: val})
            db.rollback()

            with pytest.raises(ValueError, match="append-only"):
                db.query(model).delete()
            db.rollback()

            with pytest.raises(ValueError, match="append-only"):
                db.execute(update(model).values(**{attr: val}))
            db.rollback()

            with pytest.raises(ValueError, match="append-only"):
                db.execute(delete(model))
            db.rollback()
    engine.dispose()


def test_sqlite_migration_triggers_block_raw_sql_on_all_9_tables(tmp_path):
    db_path = tmp_path / "migrated.db"
    env = os.environ.copy()
    env["DATABASE_URL"] = f"sqlite:///{db_path}"
    env["PYTHONPATH"] = str(REPO_ROOT / "backend")
    result = subprocess.run(
        [sys.executable, "-m", "alembic", "-c", "backend/alembic.ini", "upgrade", "head"],
        cwd=REPO_ROOT,
        env=env,
        capture_output=True,
        text=True,
    )
    assert result.returncode == 0, result.stderr or result.stdout

    engine = create_engine(f"sqlite:///{db_path}")
    sessions = sessionmaker(bind=engine, autoflush=False)
    with sessions() as db:
        _seed_all_nine_tables(db)
    engine.dispose()

    # Layer 3: raw SQLite UPDATE / DELETE blocked by migration triggers for all 9 tables.
    with sqlite3.connect(db_path) as conn:
        for table in ALL_DECISION_TABLES:
            with pytest.raises(sqlite3.IntegrityError, match="append-only"):
                conn.execute(f"UPDATE {table} SET id = id")
            with pytest.raises(sqlite3.IntegrityError, match="append-only"):
                conn.execute(f"DELETE FROM {table}")

    # Downgrade drops all 9 tables cleanly, re-upgrade recreates them.
    down = subprocess.run(
        [sys.executable, "-m", "alembic", "-c", "backend/alembic.ini", "downgrade", "g3b4c5d6e7f8"],
        cwd=REPO_ROOT,
        env=env,
        capture_output=True,
        text=True,
    )
    assert down.returncode == 0, down.stderr or down.stdout
    with sqlite3.connect(db_path) as conn:
        remaining = {
            row[0] for row in conn.execute("SELECT name FROM sqlite_master WHERE type='table'").fetchall()
        }
        for table in ALL_DECISION_TABLES:
            assert table not in remaining

    up_again = subprocess.run(
        [sys.executable, "-m", "alembic", "-c", "backend/alembic.ini", "upgrade", "head"],
        cwd=REPO_ROOT,
        env=env,
        capture_output=True,
        text=True,
    )
    assert up_again.returncode == 0, up_again.stderr or up_again.stdout
