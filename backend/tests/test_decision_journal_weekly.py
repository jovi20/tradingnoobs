"""Weekly check, DST 167/169h boundaries, no-grace WEEK_CLOSED, archive-overdue, restore, and improvements tests."""
from __future__ import annotations

from datetime import date, datetime, timedelta, timezone
from decimal import Decimal
from unittest.mock import patch

import pytest
from fastapi.testclient import TestClient
from sqlalchemy import create_engine
from sqlalchemy.orm import sessionmaker

from database import Base, get_db
from main import create_app
from models import (
    AccountValuationSnapshot,
    AssetMaster,
    DecisionImpulse,
    ImprovementItem,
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
from services.auth_service import get_current_user
from services import decision_journal_service, decision_read_service


@pytest.fixture
def env(tmp_path):
    engine = create_engine(
        f"sqlite:///{tmp_path / 'weekly.db'}",
        connect_args={"check_same_thread": False},
    )
    Base.metadata.create_all(engine)
    sessions = sessionmaker(bind=engine, autoflush=False, expire_on_commit=False)
    with sessions() as db:
        user = User(
            email="weekly@example.com",
            email_normalized="weekly@example.com",
            hashed_password="test",
            status="ACTIVE",
            is_active=True,
            role="user",
            timezone="America/New_York",
        )
        db.add(user)
        db.flush()
        account = TradingAccount(user_id=user.id, name="IBKR", broker="IBKR", currency="USD", is_active=True)
        db.add(account)
        db.flush()
        asset = AssetMaster(
            canonical_code="US:MSFT",
            display_symbol="MSFT",
            name="Microsoft",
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
            display_name="MSFT",
            contract_symbol="MSFT",
            status="ACTIVE",
        )
        db.add(inst)
        db.commit()
        for row in (user, account, inst):
            db.refresh(row)

    app = create_app("JOURNAL_BASELINE")

    def override_db():
        with sessions() as db:
            yield db

    app.dependency_overrides[get_db] = override_db
    app.dependency_overrides[get_current_user] = lambda: user
    with TestClient(app) as client:
        yield client, sessions, user, account, inst
    engine.dispose()


def test_week_boundaries_shanghai_and_new_york_dst_167_169_hours():
    # Asia/Shanghai Sunday 23:59 vs Monday 00:00 (UTC Sunday 15:59 vs 16:00).
    sun_2359_utc = datetime(2026, 7, 26, 15, 59, tzinfo=timezone.utc)
    mon_0000_utc = datetime(2026, 7, 26, 16, 0, tzinfo=timezone.utc)
    w_sun = decision_read_service.compute_week_window(sun_2359_utc, "Asia/Shanghai")
    w_mon = decision_read_service.compute_week_window(mon_0000_utc, "Asia/Shanghai")
    assert w_sun.week_start == date(2026, 7, 20)
    assert w_mon.week_start == date(2026, 7, 27)
    assert w_sun.ends_at == w_mon.starts_at == mon_0000_utc
    assert (w_sun.ends_at - w_sun.starts_at) == timedelta(hours=168)

    # America/New_York spring forward DST week (2026-03-08 02:00 -> 03:00): 167 hours!
    w_spring = decision_read_service.compute_week_window(
        datetime(2026, 3, 5, 18, 0, tzinfo=timezone.utc),
        "America/New_York",
    )
    assert w_spring.week_start == date(2026, 3, 2)
    assert (w_spring.ends_at - w_spring.starts_at) == timedelta(hours=167)

    # America/New_York fall back DST week (2026-11-01 02:00 -> 01:00): 169 hours!
    w_fall = decision_read_service.compute_week_window(
        datetime(2026, 10, 29, 18, 0, tzinfo=timezone.utc),
        "America/New_York",
    )
    assert w_fall.week_start == date(2026, 10, 26)
    assert (w_fall.ends_at - w_fall.starts_at) == timedelta(hours=169)


def test_no_grace_period_week_closed_replay_gap_timezone_freeze_and_restore(env):
    client, sessions, user, account, inst = env
    week1_now = datetime(2026, 7, 22, 16, 0, tzinfo=timezone.utc)  # Week 2026-07-20
    week5_now = datetime(2026, 8, 19, 16, 0, tzinfo=timezone.utc)  # 4 weeks later (3 missed weeks!)

    with patch.object(decision_journal_service, "utc_now", return_value=week1_now), patch.object(
        decision_read_service, "utc_now", return_value=week1_now
    ):
        # Last week's week_start -> 409 WEEK_CLOSED (no grace period, 0 writes).
        r_closed = client.post(
            "/api/decisions/weekly",
            json={
                "week_start": "2026-07-13",
                "mode": "FULL",
                "went_well": "late",
                "recurring_issue": "",
                "improvement": {"action": "NONE"},
            },
            headers={"Idempotency-Key": "wk-last-week"},
        )
        assert r_closed.status_code == 409
        assert r_closed.json()["error"]["code"] == "WEEK_CLOSED"
        with sessions() as db:
            assert db.query(WeeklyCheck).count() == 0

        # Create current week check with improvement REPLACE.
        create_body = {
            "week_start": "2026-07-20",
            "mode": "FULL",
            "went_well": "Stayed patient",
            "recurring_issue": "Chased open",
            "improvement": {"action": "REPLACE", "text": "No trades in first 15 minutes"},
        }
        r_w1 = client.post("/api/decisions/weekly", json=create_body, headers={"Idempotency-Key": "wk1-key"})
        assert r_w1.status_code == 201, r_w1.text
        w1 = r_w1.json()
        assert w1["week"]["timezone"] == "America/New_York"
        imp1_id = w1["current"]["improvement_public_id"]

        # Duplicate create for same week -> 409 WEEKLY_CHECK_EXISTS.
        r_dup = client.post("/api/decisions/weekly", json=create_body, headers={"Idempotency-Key": "wk1-dup"})
        assert r_dup.status_code == 409
        assert r_dup.json()["error"]["code"] == "WEEKLY_CHECK_EXISTS"

        # Withdraw weekly check does NOT withdraw improvement item.
        r_wd = client.post(
            f"/api/decisions/weekly/{w1['public_id']}/withdraw",
            json={"expected_version": 1, "reason": "Entered wrong notes"},
            headers={"Idempotency-Key": "wk1-wd"},
        )
        assert r_wd.status_code == 201
        assert r_wd.json()["current"]["status"] == "WITHDRAWN"
        assert client.get("/api/decisions/improvements").json()["active"]["public_id"] == imp1_id

        # Cannot revise while WITHDRAWN -> 409.
        r_rev_wd = client.post(
            f"/api/decisions/weekly/{w1['public_id']}/revisions",
            json={
                "expected_version": 2,
                "mode": "FULL",
                "went_well": "x",
                "recurring_issue": "y",
                "improvement": {"action": "KEEP"},
                "reason": "should fail",
            },
            headers={"Idempotency-Key": "wk1-rev-wd"},
        )
        assert r_rev_wd.status_code == 409
        assert r_rev_wd.json()["error"]["code"] == "DECISION_INVALID_TRANSITION"

        # Restore withdrawn check -> v3 COMPLETED.
        r_rest = client.post(
            f"/api/decisions/weekly/{w1['public_id']}/restore",
            json={"expected_version": 2, "reason": "Restoring after double-check"},
            headers={"Idempotency-Key": "wk1-restore"},
        )
        assert r_rest.status_code == 201, r_rest.text
        assert r_rest.json()["current"]["status"] == "COMPLETED"
        assert r_rest.json()["current"]["change_kind"] == "RESTORE"

    # Change user timezone AND advance 4 weeks (3 missed weeks: 07-27, 08-03, 08-10).
    user.timezone = "Asia/Shanghai"
    with sessions() as db:
        db.query(User).filter_by(id=user.id).update({"timezone": "Asia/Shanghai"})
        # Add a journal entry inside week 1 (2026-07-20..26) AFTER week 1 was originally created.
        db.add(JournalEntry(user_id=user.id, date=date(2026, 7, 25), content="A" * 100))
        db.commit()

    with patch.object(decision_journal_service, "utc_now", return_value=week5_now), patch.object(
        decision_read_service, "utc_now", return_value=week5_now
    ):
        # Same idempotency key replayed weeks later STILL returns original week 1 response!
        r_replay = client.post("/api/decisions/weekly", json=create_body, headers={"Idempotency-Key": "wk1-key"})
        assert r_replay.status_code == 201
        assert r_replay.json() == w1

        # History shows 3 missed weeks (check=None, missing=True) plus week 1 with its FROZEN NY timezone!
        history = client.get("/api/decisions/weekly?limit=5").json()
        assert len(history) == 5
        by_start = {item["week"]["week_start"]: item for item in history}
        assert by_start["2026-08-17"]["missing"] is True
        assert by_start["2026-08-10"]["missing"] is True
        assert by_start["2026-08-03"]["missing"] is True
        assert by_start["2026-07-27"]["missing"] is True
        assert by_start["2026-07-20"]["missing"] is False
        assert by_start["2026-07-20"]["week"]["timezone"] == "America/New_York"

        # Revising past week 1 recomputes summary_snapshot over FROZEN week 1 bounds (picks up new journal entry!)
        # while v1 snapshot keeps original journal_entry_count == 0.
        r_rev_past = client.post(
            f"/api/decisions/weekly/{w1['public_id']}/revisions",
            json={
                "expected_version": 3,
                "mode": "FULL",
                "went_well": "Added missed note",
                "recurring_issue": "Chased open",
                "improvement": {"action": "KEEP", "expected_active_public_id": imp1_id},
                "reason": "Update past week reflection",
            },
            headers={"Idempotency-Key": "wk1-rev-past"},
        )
        assert r_rev_past.status_code == 201, r_rev_past.text
        rev_past = r_rev_past.json()
        assert rev_past["week"]["timezone"] == "America/New_York"
        assert rev_past["versions"][0]["summary_snapshot"]["journal_entry_count"] == 0
        assert rev_past["current"]["summary_snapshot"]["journal_entry_count"] == 1


def test_weekly_summary_blocks_quick_eligibility_archive_overdue_and_improvement_lifecycle(env):
    client, sessions, user, account, inst = env
    # Current week in America/New_York: 2026-07-20 .. 2026-07-27 (starts_at = 2026-07-20T04:00:00Z)
    now = datetime(2026, 7, 23, 15, 0, tzinfo=timezone.utc)

    with patch.object(decision_journal_service, "utc_now", return_value=now), patch.object(
        decision_read_service, "utc_now", return_value=now
    ):
        # Initially zero trades, zero impulses -> quick_eligible is True, but KEEP fails without active improvement.
        cur0 = client.get("/api/decisions/weekly/current").json()
        assert cur0["quick_eligible"]["eligible"] is True
        assert cur0["unbooked"]["note"] == "港股、期权、USDT 成交尚未入账"

        r_keep_none = client.post(
            "/api/decisions/weekly",
            json={
                "week_start": "2026-07-20",
                "mode": "QUICK_NO_CHANGE",
                "improvement": {"action": "KEEP"},
            },
            headers={"Idempotency-Key": "qk-keep-none"},
        )
        assert r_keep_none.status_code == 409
        assert r_keep_none.json()["error"]["code"] == "IMPROVEMENT_ACTIVE_CONFLICT"

        # QUICK_NO_CHANGE with REPLACE is disallowed -> 409 WEEKLY_CHECK_QUICK_NOT_ALLOWED.
        r_qk_replace = client.post(
            "/api/decisions/weekly",
            json={
                "week_start": "2026-07-20",
                "mode": "QUICK_NO_CHANGE",
                "improvement": {"action": "REPLACE", "text": "New rule"},
            },
            headers={"Idempotency-Key": "qk-replace"},
        )
        assert r_qk_replace.status_code == 409
        assert r_qk_replace.json()["error"]["code"] == "WEEKLY_CHECK_QUICK_NOT_ALLOWED"
        assert "IMPROVEMENT_REPLACE_NOT_ALLOWED" in r_qk_replace.json()["detail"]["blocking_reasons"]

        # Create 2 impulses:
        # 1) Overdue: occurred 2026-07-15, cooldown_until 2026-07-16 < week starts_at (2026-07-20T04:00Z).
        # 2) Due this week: occurred 2026-07-19T10:00Z, cooldown_until 2026-07-20T10:00Z >= starts_at and <= now.
        imp_overdue = client.post(
            "/api/decisions/impulses",
            json={
                "contrarian_answer": "WOULD_NOT_BUY",
                "symbol": "MSFT",
                "market": "US",
                "intended_action": "BUY",
                "trigger_type": "NEWS",
                "cooldown_hours": 24,
                "backfill": {"occurred_at": "2026-07-15T12:00:00Z", "reason": "old"},
            },
            headers={"Idempotency-Key": "imp-ov"},
        ).json()
        imp_this_week_due = client.post(
            "/api/decisions/impulses",
            json={
                "contrarian_answer": "UNSURE",
                "symbol": "MSFT",
                "market": "US",
                "intended_action": "BUY",
                "trigger_type": "NEWS",
                "cooldown_hours": 24,
                "backfill": {"occurred_at": "2026-07-19T10:00:00Z", "reason": "due this week"},
            },
            headers={"Idempotency-Key": "imp-twd"},
        ).json()

        # Seed a trade without reason (pending_reasons), Finhub check, JournalEntry, and ValuationSnapshot.
        with sessions() as db:
            pos = TradingPosition(
                user_id=user.id,
                account_id=account.id,
                instrument_id=inst.id,
                status=TradingPositionStatus.OPEN,
                side=TradingPositionSide.LONG,
                opened_at=datetime(2026, 7, 21, 14, 0, tzinfo=timezone.utc),
                base_currency="USD",
                cost_basis_method="FIFO",
                quantity_opened=Decimal("5"),
                quantity_closed=Decimal("0"),
                financially_open=True,
            )
            db.add(pos)
            db.flush()
            db.add(
                PositionEvent(
                    user_id=user.id,
                    position_id=pos.id,
                    account_id=account.id,
                    instrument_id=inst.id,
                    event_type=PositionEventType.OPEN,
                    event_time=datetime(2026, 7, 21, 14, 0, tzinfo=timezone.utc),
                    sequence_no=1,
                    quantity=Decimal("5"),
                    price=Decimal("400"),
                    currency="USD",
                    input_source="MANUAL",
                )
            )
            db.add(
                ResearchExecutionCheck(
                    user_id=user.id,
                    source_system="FINHUB",
                    brief_id="2026-07-21-morning",
                    brief_date="2026-07-21",
                    subject_label="MSFT",
                    excerpt="Watch guidance",
                    execution_status="FOLLOWED",
                    next_improvement="Wait for earnings call",
                    linked_position_public_ids=[],
                    checked_at=datetime(2026, 7, 21, 21, 0, tzinfo=timezone.utc),
                )
            )
            db.add(JournalEntry(user_id=user.id, date=date(2026, 7, 22), content="X" * 120))
            db.add(
                AccountValuationSnapshot(
                    user_id=user.id,
                    account_id=account.id,
                    amount=Decimal("50000"),
                    currency="USD",
                    as_of=datetime(2026, 7, 22, 12, 0, tzinfo=timezone.utc),
                    source="MANUAL",
                    note="NAV",
                    request_id="snap-1",
                )
            )
            db.commit()

        cur = client.get("/api/decisions/weekly/current").json()
        assert len(cur["trades"]) == 1
        assert len(cur["pending_reasons"]) == 1
        assert len(cur["impulses_due"]) == 2
        assert [i["public_id"] for i in cur["impulses_overdue"]] == [imp_overdue["public_id"]]
        assert len(cur["finhub_checks"]) == 1
        assert cur["finhub_next_improvements"] == ["Wait for earnings call"]
        assert cur["journal_entries_count"] == 1
        assert len(cur["journal_entries"][0]["excerpt"]) == 80
        assert len(cur["open_positions"]) == 1
        assert len(cur["latest_snapshots"]["subtotals"]) == 1
        assert cur["quick_eligible"]["eligible"] is False
        assert set(cur["quick_eligible"]["blocking_reasons"]) == {"TRADES_PRESENT", "IMPULSES_AWAITING_REVIEW"}

        # Archive overdue with wrong week_start -> 409 WEEK_CLOSED.
        r_arch_bad = client.post(
            "/api/decisions/impulses/archive-overdue",
            json={"week_start": "2026-07-13"},
            headers={"Idempotency-Key": "arch-bad"},
        )
        assert r_arch_bad.status_code == 409
        assert r_arch_bad.json()["error"]["code"] == "WEEK_CLOSED"

        # Archive overdue with current week_start archives ONLY imp_overdue, NOT imp_this_week_due!
        r_arch = client.post(
            "/api/decisions/impulses/archive-overdue",
            json={"week_start": "2026-07-20"},
            headers={"Idempotency-Key": "arch-ok"},
        )
        assert r_arch.status_code == 200, r_arch.text
        assert r_arch.json()["archived_impulse_public_ids"] == [imp_overdue["public_id"]]
        archived_detail = client.get(f"/api/decisions/impulses/{imp_overdue['public_id']}").json()
        assert archived_detail["current"]["status"] == "ARCHIVED_UNREVIEWED"
        assert archived_detail["current"]["reason"] == "断更归档：周检时冷静期已过，未复核"
        still_open = client.get(f"/api/decisions/impulses/{imp_this_week_due['public_id']}").json()
        assert still_open["current"]["status"] == "OPEN"

        # Late review of archived impulse counts in late_reviewed, NOT reviewed_total!
        r_late = client.post(
            f"/api/decisions/impulses/{imp_overdue['public_id']}/reviews",
            json={"expected_version": 2, "outcome": "ABANDONED", "reason": "Late catch-up"},
            headers={"Idempotency-Key": "late-rev"},
        )
        assert r_late.status_code == 201
        assert r_late.json()["is_late_reviewed"] is True
        mir = client.get("/api/decisions/mirror?symbol=MSFT&market=US").json()
        assert mir["review_counts"]["late_reviewed"] == 1
        assert mir["review_counts"]["abandoned"] == 0
        assert mir["review_counts"]["reviewed_total"] == 0

        # Create weekly check with improvement #1, then revise to REPLACE with improvement #2 -> #1 becomes SUPERSEDED.
        wk1 = client.post(
            "/api/decisions/weekly",
            json={
                "week_start": "2026-07-20",
                "mode": "FULL",
                "went_well": "A",
                "recurring_issue": "B",
                "improvement": {"action": "REPLACE", "text": "Rule 1"},
            },
            headers={"Idempotency-Key": "imp-life-1"},
        ).json()
        impr1_id = wk1["current"]["improvement_public_id"]

        # Expected active conflict check.
        r_wrong_exp = client.post(
            f"/api/decisions/weekly/{wk1['public_id']}/revisions",
            json={
                "expected_version": 1,
                "mode": "FULL",
                "went_well": "A",
                "recurring_issue": "B",
                "improvement": {"action": "KEEP", "expected_active_public_id": "wrong-id"},
                "reason": "conflict test",
            },
            headers={"Idempotency-Key": "imp-life-conflict"},
        )
        assert r_wrong_exp.status_code == 409
        assert r_wrong_exp.json()["error"]["code"] == "IMPROVEMENT_ACTIVE_CONFLICT"

        wk2 = client.post(
            f"/api/decisions/weekly/{wk1['public_id']}/revisions",
            json={
                "expected_version": 1,
                "mode": "FULL",
                "went_well": "A",
                "recurring_issue": "B",
                "improvement": {"action": "REPLACE", "text": "Rule 2", "expected_active_public_id": impr1_id},
                "reason": "Switch focus",
            },
            headers={"Idempotency-Key": "imp-life-2"},
        ).json()
        impr2_id = wk2["current"]["improvement_public_id"]
        assert impr2_id != impr1_id

        imprs = client.get("/api/decisions/improvements").json()
        assert imprs["active"]["public_id"] == impr2_id
        by_id = {item["public_id"]: item for item in imprs["history"]}
        assert by_id[impr1_id]["current"]["status"] == "SUPERSEDED"
        assert by_id[impr1_id]["current"]["superseded_by_public_id"] == impr2_id

        # Superseded improvement cannot be revised or withdrawn -> 409.
        assert client.post(
            f"/api/decisions/improvements/{impr1_id}/revisions",
            json={"expected_version": 2, "text": "Edited old", "reason": "nope"},
            headers={"Idempotency-Key": "imp-life-sup-rev"},
        ).status_code == 409
        assert client.post(
            f"/api/decisions/improvements/{impr1_id}/withdraw",
            json={"expected_version": 2, "reason": "nope"},
            headers={"Idempotency-Key": "imp-life-sup-wd"},
        ).status_code == 409

        # Quick check works cleanly on an empty subsequent week with KEEP.
        next_week = datetime(2026, 7, 29, 15, 0, tzinfo=timezone.utc)
        # First clear the due impulse from previous week so awaiting_review == 0.
        assert client.post(
            f"/api/decisions/impulses/{imp_this_week_due['public_id']}/reviews",
            json={"expected_version": 1, "outcome": "ABANDONED"},
            headers={"Idempotency-Key": "clear-due"},
        ).status_code == 201

    with patch.object(decision_journal_service, "utc_now", return_value=next_week), patch.object(
        decision_read_service, "utc_now", return_value=next_week
    ):
        r_qk_ok = client.post(
            "/api/decisions/weekly",
            json={
                "week_start": "2026-07-27",
                "mode": "QUICK_NO_CHANGE",
                "improvement": {"action": "KEEP", "expected_active_public_id": impr2_id},
            },
            headers={"Idempotency-Key": "qk-ok"},
        )
        assert r_qk_ok.status_code == 201, r_qk_ok.text
        assert r_qk_ok.json()["current"]["completion_mode"] == "QUICK_NO_CHANGE"
