"""API contract, validation, cooldown, state machine, manual price, and mirror tests."""
from __future__ import annotations

from datetime import date, datetime, timedelta, timezone
from decimal import Decimal
from unittest.mock import patch

import pytest
from fastapi.testclient import TestClient
from sqlalchemy import create_engine, event
from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import sessionmaker

from database import Base, get_db
from main import create_app
from models import (
    AssetMaster,
    DecisionImpulse,
    DecisionManualPrice,
    DecisionPriceEvaluation,
    PositionEvent,
    PositionEventType,
    TradeInstrument,
    TradeInstrumentType,
    TradingAccount,
    TradingPosition,
    TradingPositionSide,
    TradingPositionStatus,
    User,
)
from services.auth_service import get_current_user
from services import decision_journal_service, decision_read_service


@pytest.fixture
def env(tmp_path):
    engine = create_engine(
        f"sqlite:///{tmp_path / 'decisions.db'}",
        connect_args={"check_same_thread": False},
    )
    Base.metadata.create_all(engine)
    sessions = sessionmaker(bind=engine, autoflush=False, expire_on_commit=False)
    with sessions() as db:
        user = User(
            email="trader@example.com",
            email_normalized="trader@example.com",
            hashed_password="test",
            status="ACTIVE",
            is_active=True,
            role="user",
            timezone="America/New_York",
        )
        db.add(user)
        db.flush()
        account = TradingAccount(
            user_id=user.id,
            name="IBKR",
            broker="IBKR",
            currency="USD",
            is_active=True,
        )
        db.add(account)
        db.flush()
        us_asset = AssetMaster(
            canonical_code="US:NVDA",
            display_symbol="NVDA",
            name="NVIDIA",
            asset_type="STOCK",
            quote_currency="USD",
            country_code="US",
            status="ACTIVE",
            metadata_json={"journal_identity_v1": {"market": "US"}},
        )
        crypto_asset = AssetMaster(
            canonical_code="CRYPTO:BTC",
            display_symbol="BTC",
            name="Bitcoin",
            asset_type="CRYPTO",
            quote_currency="USD",
            status="ACTIVE",
            metadata_json={"journal_identity_v1": {"market": "CRYPTO"}},
        )
        db.add_all([us_asset, crypto_asset])
        db.flush()
        us_inst = TradeInstrument(
            asset_id=us_asset.id,
            instrument_type=TradeInstrumentType.SPOT,
            display_name="NVDA",
            contract_symbol="NVDA",
            status="ACTIVE",
        )
        crypto_inst = TradeInstrument(
            asset_id=crypto_asset.id,
            instrument_type=TradeInstrumentType.SPOT,
            display_name="BTC",
            contract_symbol="BTC",
            status="ACTIVE",
        )
        db.add_all([us_inst, crypto_inst])
        db.flush()
        pos = TradingPosition(
            user_id=user.id,
            account_id=account.id,
            instrument_id=us_inst.id,
            status=TradingPositionStatus.OPEN,
            side=TradingPositionSide.LONG,
            opened_at=datetime(2026, 7, 20, 14, 0, tzinfo=timezone.utc),
            base_currency="USD",
            cost_basis_method="FIFO",
            quantity_opened=Decimal("10"),
            quantity_closed=Decimal("0"),
        )
        db.add(pos)
        db.flush()
        trade_event = PositionEvent(
            user_id=user.id,
            position_id=pos.id,
            account_id=account.id,
            instrument_id=us_inst.id,
            event_type=PositionEventType.OPEN,
            event_time=datetime(2026, 7, 20, 14, 30, tzinfo=timezone.utc),
            sequence_no=1,
            quantity=Decimal("10"),
            price=Decimal("120.50"),
            currency="USD",
            input_source="MANUAL",
        )
        db.add(trade_event)
        db.commit()
        for row in (user, account, pos, trade_event):
            db.refresh(row)

    app = create_app("JOURNAL_BASELINE")

    def override_db():
        with sessions() as db:
            yield db

    app.dependency_overrides[get_db] = override_db
    app.dependency_overrides[get_current_user] = lambda: user
    with TestClient(app) as client:
        yield client, sessions, user, account, pos, trade_event, engine
    engine.dispose()


def impulse_payload(**overrides):
    base = {
        "contrarian_answer": "WOULD_NOT_BUY",
        "symbol": "  nvda ",
        "market": "US",
        "intended_action": "BUY",
        "trigger_type": "SURGE_CHASE",
        "trigger_note": "Up 8% intraday",
        "intent_note": "Chase breakout",
        "seen_price": {"price": "125.50", "currency": "USD", "source": "IBKR TWS"},
    }
    base.update(overrides)
    return base


def test_live_and_backfill_creation_clock_and_validation(env):
    client, sessions, user, *_ = env

    # LIVE creation: occurred_at and created_at come from the same DB clock; default cooldown=24h.
    resp = client.post(
        "/api/decisions/impulses",
        json=impulse_payload(),
        headers={"Idempotency-Key": "live-1", "X-Request-ID": "req-live-1"},
    )
    assert resp.status_code == 201, resp.text
    live = resp.json()
    assert live["entry_mode"] == "LIVE"
    assert live["occurred_at"] == live["recorded_at"]
    assert live["current"]["symbol"] == "NVDA"
    assert live["display_state"] == "COOLING"
    occurred = datetime.fromisoformat(live["occurred_at"].replace("Z", "+00:00"))
    cooldown = datetime.fromisoformat(live["current"]["cooldown_until"].replace("Z", "+00:00"))
    assert cooldown - occurred == timedelta(hours=24)
    with sessions() as db:
        head = db.query(DecisionImpulse).filter_by(public_id=live["public_id"]).one()
        assert head.request_id == "req-live-1"
        assert head.occurred_at == head.created_at

    # Extra forbidden fields rejected with 422.
    for forbidden_field in (
        {"created_at": "2026-07-01T00:00:00Z"},
        {"recorded_at": "2026-07-01T00:00:00Z"},
        {"version_no": 1},
        {"user_id": 999},
    ):
        r = client.post(
            "/api/decisions/impulses",
            json=impulse_payload(**forbidden_field),
            headers={"Idempotency-Key": f"extra-{next(iter(forbidden_field))}"},
        )
        assert r.status_code == 422, r.text

    # Missing intended_action, empty symbol, bad cooldown_hours, invalid seen_price -> 422.
    no_action = impulse_payload()
    del no_action["intended_action"]
    assert client.post("/api/decisions/impulses", json=no_action, headers={"Idempotency-Key": "no-act"}).status_code == 422
    assert client.post("/api/decisions/impulses", json=impulse_payload(symbol="   "), headers={"Idempotency-Key": "no-sym"}).status_code == 422
    assert client.post("/api/decisions/impulses", json=impulse_payload(cooldown_hours=0), headers={"Idempotency-Key": "cd-0"}).status_code == 422
    assert client.post("/api/decisions/impulses", json=impulse_payload(cooldown_hours=721), headers={"Idempotency-Key": "cd-721"}).status_code == 422
    assert client.post("/api/decisions/impulses", json=impulse_payload(seen_price={"price": "0", "currency": "USD", "source": "x"}), headers={"Idempotency-Key": "sp-0"}).status_code == 422
    assert client.post("/api/decisions/impulses", json=impulse_payload(seen_price={"price": "10", "currency": "USD", "source": "   "}), headers={"Idempotency-Key": "sp-src"}).status_code == 422

    # Backfill rules with pinned clock.
    now = datetime(2026, 7, 24, 15, 0, tzinfo=timezone.utc)
    with patch.object(decision_journal_service, "utc_now", return_value=now), patch.object(
        decision_read_service, "utc_now", return_value=now
    ):
        # Future occurred_at rejected.
        r_future = client.post(
            "/api/decisions/impulses",
            json=impulse_payload(backfill={"occurred_at": "2026-07-24T16:00:00Z", "reason": "late"}),
            headers={"Idempotency-Key": "bf-future"},
        )
        assert r_future.status_code == 422
        assert r_future.json()["error"]["code"] == "DECISION_VALIDATION_FAILED"

        # Older than 30 days rejected.
        r_old = client.post(
            "/api/decisions/impulses",
            json=impulse_payload(backfill={"occurred_at": "2026-06-20T00:00:00Z", "reason": "too old"}),
            headers={"Idempotency-Key": "bf-old"},
        )
        assert r_old.status_code == 422

        # Empty reason rejected.
        r_no_reason = client.post(
            "/api/decisions/impulses",
            json=impulse_payload(backfill={"occurred_at": "2026-07-20T10:00:00", "reason": "   "}),
            headers={"Idempotency-Key": "bf-noreason"},
        )
        assert r_no_reason.status_code == 422

        # DST nonexistent / ambiguous local times rejected (America/New_York).
        with patch.object(
            decision_journal_service, "utc_now", return_value=datetime(2026, 3, 15, 12, 0, tzinfo=timezone.utc)
        ):
            r_nonexist = client.post(
                "/api/decisions/impulses",
                json=impulse_payload(backfill={"occurred_at": "2026-03-08T02:30:00", "reason": "spring gap"}),
                headers={"Idempotency-Key": "bf-dst-1"},
            )
            assert r_nonexist.status_code == 422
            assert r_nonexist.json()["error"]["code"] == "NONEXISTENT_LOCAL_TIME"

        with patch.object(
            decision_journal_service, "utc_now", return_value=datetime(2026, 11, 5, 12, 0, tzinfo=timezone.utc)
        ):
            r_ambig = client.post(
                "/api/decisions/impulses",
                json=impulse_payload(backfill={"occurred_at": "2026-11-01T01:30:00", "reason": "fall overlap"}),
                headers={"Idempotency-Key": "bf-dst-2"},
            )
            assert r_ambig.status_code == 422
            assert r_ambig.json()["error"]["code"] == "AMBIGUOUS_LOCAL_TIME"

        # Valid backfill in local America/New_York time (EDT = UTC-4).
        r_ok = client.post(
            "/api/decisions/impulses",
            json=impulse_payload(
                cooldown_hours=48,
                backfill={"occurred_at": "2026-07-20T10:00:00", "reason": "Logged after market close"},
            ),
            headers={"Idempotency-Key": "bf-ok"},
        )
        assert r_ok.status_code == 201, r_ok.text
        bf = r_ok.json()
        assert bf["entry_mode"] == "BACKFILL"
        assert bf["backfill_reason"] == "Logged after market close"
        assert bf["occurred_at"] == "2026-07-20T14:00:00Z"
        assert bf["current"]["cooldown_until"] == "2026-07-22T14:00:00Z"
        assert bf["display_state"] == "AWAITING_REVIEW"


def test_cooldown_revision_frozen_first_review_and_state_machine(env):
    client, sessions, user, account, pos, trade_event, _ = env
    t0 = datetime(2026, 7, 20, 14, 0, tzinfo=timezone.utc)
    t_now = datetime(2026, 7, 20, 15, 0, tzinfo=timezone.utc)

    with patch.object(decision_journal_service, "utc_now", return_value=t_now), patch.object(
        decision_read_service, "utc_now", return_value=t_now
    ):
        created = client.post(
            "/api/decisions/impulses",
            json=impulse_payload(
                cooldown_hours=24,
                backfill={"occurred_at": t0.isoformat(), "reason": "backfill t0"},
            ),
            headers={"Idempotency-Key": "sm-create"},
        ).json()
        imp_id = created["public_id"]

        # Setting cooldown to the past (< now) is rejected.
        r_past = client.post(
            f"/api/decisions/impulses/{imp_id}/revisions",
            json={
                "expected_version": 1,
                "reason": "shorten to past",
                "cooldown_until": (t_now - timedelta(minutes=1)).isoformat(),
            },
            headers={"Idempotency-Key": "sm-cd-past"},
        )
        assert r_past.status_code == 422

        # Setting cooldown > occurred_at + 720h is rejected.
        r_over = client.post(
            f"/api/decisions/impulses/{imp_id}/revisions",
            json={
                "expected_version": 1,
                "reason": "too far",
                "cooldown_until": (t0 + timedelta(hours=721)).isoformat(),
            },
            headers={"Idempotency-Key": "sm-cd-over"},
        )
        assert r_over.status_code == 422

        # Extending cooldown while OPEN succeeds (v2).
        r_ext = client.post(
            f"/api/decisions/impulses/{imp_id}/revisions",
            json={
                "expected_version": 1,
                "reason": "extend cooldown",
                "cooldown_until": (t0 + timedelta(hours=48)).isoformat(),
            },
            headers={"Idempotency-Key": "sm-cd-ext"},
        )
        assert r_ext.status_code == 201, r_ext.text
        assert r_ext.json()["current"]["version_no"] == 2

        # Stale expected_version returns 409 DECISION_VERSION_CONFLICT.
        r_conflict = client.post(
            f"/api/decisions/impulses/{imp_id}/revisions",
            json={"expected_version": 1, "reason": "stale", "trigger_note": "x"},
            headers={"Idempotency-Key": "sm-stale"},
        )
        assert r_conflict.status_code == 409
        assert r_conflict.json()["error"]["code"] == "DECISION_VERSION_CONFLICT"

        # Review as EXECUTED linking trade at t0+30m (< baseline cooldown t0+48h) -> v3.
        r_rev = client.post(
            f"/api/decisions/impulses/{imp_id}/reviews",
            json={
                "expected_version": 2,
                "outcome": "EXECUTED",
                "position_event_public_ids": [trade_event.public_id],
                "judgement": "WRONG",
                "review_note": "Bought too early",
            },
            headers={"Idempotency-Key": "sm-review-1"},
        )
        assert r_rev.status_code == 201, r_rev.text
        rev3 = r_rev.json()
        assert rev3["display_state"] == "EXECUTED"
        assert rev3["reviewed_before_cooldown_end"] is True

        # Non-OPEN state cannot revise cooldown_until -> 409 DECISION_INVALID_TRANSITION.
        r_non_open_cd = client.post(
            f"/api/decisions/impulses/{imp_id}/revisions",
            json={
                "expected_version": 3,
                "reason": "try cooldown change after review",
                "cooldown_until": (t0 + timedelta(hours=72)).isoformat(),
            },
            headers={"Idempotency-Key": "sm-nonopen-cd"},
        )
        assert r_non_open_cd.status_code == 409
        assert r_non_open_cd.json()["error"]["code"] == "DECISION_INVALID_TRANSITION"

        # Non-OPEN state CAN revise content fields (seen_price, notes) and preserves status & reviewed_before_cooldown_end -> v4.
        r_content = client.post(
            f"/api/decisions/impulses/{imp_id}/revisions",
            json={
                "expected_version": 3,
                "reason": "fix trigger note",
                "trigger_note": "Updated note",
                "clear_seen_price": True,
            },
            headers={"Idempotency-Key": "sm-content"},
        )
        assert r_content.status_code == 201, r_content.text
        rev4 = r_content.json()
        assert rev4["current"]["status"] == "EXECUTED"
        assert rev4["current"]["seen_price"] is None
        assert rev4["reviewed_before_cooldown_end"] is True
        assert len(rev4["current"]["links"]) == 1

        # REVISE_REVIEW without reason -> 422.
        r_no_reason = client.post(
            f"/api/decisions/impulses/{imp_id}/reviews",
            json={"expected_version": 4, "outcome": "ABANDONED"},
            headers={"Idempotency-Key": "sm-rev-noreason"},
        )
        assert r_no_reason.status_code == 422

        # EXECUTED_PENDING_LINK without pending_link_note -> 422.
        r_no_note = client.post(
            f"/api/decisions/impulses/{imp_id}/reviews",
            json={
                "expected_version": 4,
                "outcome": "EXECUTED_PENDING_LINK",
                "reason": "change to pending link",
            },
            headers={"Idempotency-Key": "sm-rev-nonote"},
        )
        assert r_no_note.status_code == 422

        # EXECUTED -> ABANDONED with reason -> v5 clears current links, keeps v3/v4 links intact.
        r_ab = client.post(
            f"/api/decisions/impulses/{imp_id}/reviews",
            json={
                "expected_version": 4,
                "outcome": "ABANDONED",
                "reason": "Linked wrong trade",
            },
            headers={"Idempotency-Key": "sm-to-abandoned"},
        )
        assert r_ab.status_code == 201, r_ab.text
        rev5 = r_ab.json()
        assert rev5["current"]["status"] == "ABANDONED"
        assert rev5["current"]["links"] == []
        assert len(rev5["versions"][2]["links"]) == 1

        # ABANDONED -> EXECUTED_PENDING_LINK -> v6.
        r_pl = client.post(
            f"/api/decisions/impulses/{imp_id}/reviews",
            json={
                "expected_version": 5,
                "outcome": "EXECUTED_PENDING_LINK",
                "pending_link_note": "HK stock not yet booked",
                "reason": "Actually executed in HK account",
            },
            headers={"Idempotency-Key": "sm-to-pending"},
        )
        assert r_pl.status_code == 201, r_pl.text
        assert r_pl.json()["current"]["status"] == "EXECUTED_PENDING_LINK"

        # Withdraw -> v7.
        r_wd = client.post(
            f"/api/decisions/impulses/{imp_id}/withdraw",
            json={"expected_version": 6, "reason": "Duplicate record"},
            headers={"Idempotency-Key": "sm-withdraw"},
        )
        assert r_wd.status_code == 201, r_wd.text
        assert r_wd.json()["display_state"] == "WITHDRAWN"

        # WITHDRAWN is terminal: revise, review, withdraw, manual-prices all return 409.
        for path, body, key in (
            (f"/api/decisions/impulses/{imp_id}/revisions", {"expected_version": 7, "reason": "nope", "trigger_note": "x"}, "wd-1"),
            (f"/api/decisions/impulses/{imp_id}/reviews", {"expected_version": 7, "outcome": "ABANDONED", "reason": "nope"}, "wd-2"),
            (f"/api/decisions/impulses/{imp_id}/withdraw", {"expected_version": 7, "reason": "nope"}, "wd-3"),
            (
                f"/api/decisions/impulses/{imp_id}/manual-prices",
                {
                    "kind": "PRICE_OBSERVATION",
                    "observed_date": "2026-07-20",
                    "price": "100",
                    "currency": "USD",
                    "source_note": "IBKR",
                },
                "wd-4",
            ),
        ):
            res = client.post(path, json=body, headers={"Idempotency-Key": key})
            assert res.status_code == 409, f"{path}: {res.text}"
            assert res.json()["error"]["code"] == "DECISION_INVALID_TRANSITION"

        # Non-existent impulse returns 404.
        assert client.get("/api/decisions/impulses/does-not-exist").status_code == 404


def test_reviewed_before_cooldown_end_stays_frozen_for_pending_link(env):
    client, sessions, *_ = env
    t0 = datetime(2026, 7, 20, 14, 0, tzinfo=timezone.utc)
    # Use a real future cooldown relative to DB server_default created_at so first review created_at < cooldown_until.
    now_live = datetime.now(timezone.utc)
    created = client.post(
        "/api/decisions/impulses",
        json=impulse_payload(cooldown_hours=48),
        headers={"Idempotency-Key": "freeze-1"},
    ).json()
    imp_id = created["public_id"]

    # First review immediately (created_at < occurred_at + 48h).
    r1 = client.post(
        f"/api/decisions/impulses/{imp_id}/reviews",
        json={
            "expected_version": 1,
            "outcome": "EXECUTED_PENDING_LINK",
            "pending_link_note": "HK stock",
        },
        headers={"Idempotency-Key": "freeze-2"},
    )
    assert r1.status_code == 201, r1.text
    assert r1.json()["reviewed_before_cooldown_end"] is True

    # Revise content later (even when simulated clock is past cooldown_until).
    future_time = now_live + timedelta(days=5)
    with patch.object(decision_journal_service, "utc_now", return_value=future_time), patch.object(
        decision_read_service, "utc_now", return_value=future_time
    ):
        r2 = client.post(
            f"/api/decisions/impulses/{imp_id}/revisions",
            json={"expected_version": 2, "reason": "clarify intent", "intent_note": "revised"},
            headers={"Idempotency-Key": "freeze-3"},
        )
        assert r2.status_code == 201
        assert r2.json()["reviewed_before_cooldown_end"] is True

        r3 = client.post(
            f"/api/decisions/impulses/{imp_id}/reviews",
            json={
                "expected_version": 3,
                "outcome": "EXECUTED_PENDING_LINK",
                "pending_link_note": "Still pending",
                "reason": "update note",
            },
            headers={"Idempotency-Key": "freeze-4"},
        )
        assert r3.status_code == 201
        assert r3.json()["reviewed_before_cooldown_end"] is True


def test_manual_prices_check_constraints_revisions_and_withdraw(env):
    client, sessions, user, *_ = env
    now = datetime(2026, 7, 24, 15, 0, tzinfo=timezone.utc)
    with patch.object(decision_journal_service, "utc_now", return_value=now), patch.object(
        decision_read_service, "utc_now", return_value=now
    ):
        imp = client.post(
            "/api/decisions/impulses",
            json=impulse_payload(
                backfill={"occurred_at": "2026-07-20T14:00:00Z", "reason": "past"}
            ),
            headers={"Idempotency-Key": "mp-imp"},
        ).json()
        imp_id = imp["public_id"]

        # Future observed_date rejected (America/New_York today is 2026-07-24).
        r_future = client.post(
            f"/api/decisions/impulses/{imp_id}/manual-prices",
            json={
                "kind": "PRICE_OBSERVATION",
                "observed_date": "2026-07-25",
                "price": "120.00",
                "currency": "USD",
                "source_note": "Yahoo",
            },
            headers={"Idempotency-Key": "mp-future"},
        )
        assert r_future.status_code == 422

        # Kind payload mismatches rejected.
        for idx, bad in enumerate(
            (
                {"kind": "PRICE_OBSERVATION", "observed_date": "2026-07-24", "currency": "USD", "source_note": "Yahoo"},
                {"kind": "PRICE_OBSERVATION", "observed_date": "2026-07-24", "price": "10", "touch_result": "TOUCHED", "currency": "USD", "source_note": "Yahoo"},
                {"kind": "TOUCH_CONFIRMATION", "observed_date": "2026-07-24", "price": "10", "currency": "USD", "source_note": "Yahoo"},
            )
        ):
            assert client.post(
                f"/api/decisions/impulses/{imp_id}/manual-prices",
                json=bad,
                headers={"Idempotency-Key": f"mp-bad-{idx}"},
            ).status_code == 422

        # Create PRICE_OBSERVATION and TOUCH_CONFIRMATION.
        r_obs = client.post(
            f"/api/decisions/impulses/{imp_id}/manual-prices",
            json={
                "kind": "PRICE_OBSERVATION",
                "observed_date": "2026-07-24",
                "price": "118.12345678",
                "currency": "USD",
                "source_note": "TradingView close",
            },
            headers={"Idempotency-Key": "mp-obs-1"},
        )
        assert r_obs.status_code == 201, r_obs.text
        obs = r_obs.json()
        assert Decimal(obs["price"]) == Decimal("118.12345678")
        assert obs["evaluation_public_id"] is None

        r_touch = client.post(
            f"/api/decisions/impulses/{imp_id}/manual-prices",
            json={
                "kind": "TOUCH_CONFIRMATION",
                "observed_date": "2026-07-24",
                "currency": "USD",
                "touch_result": "TOUCHED",
                "source_note": "Checked daily low on broker",
            },
            headers={"Idempotency-Key": "mp-touch-1"},
        )
        assert r_touch.status_code == 201, r_touch.text
        assert r_touch.json()["touch_result"] == "TOUCHED"

        # Revise observation -> linear chain.
        r_rev = client.post(
            f"/api/decisions/manual-prices/{obs['public_id']}/revisions",
            json={
                "kind": "PRICE_OBSERVATION",
                "observed_date": "2026-07-24",
                "price": "119.50",
                "currency": "USD",
                "source_note": "Corrected close",
                "reason": "Typo in original price",
            },
            headers={"Idempotency-Key": "mp-obs-rev"},
        )
        assert r_rev.status_code == 201, r_rev.text
        obs_v2 = r_rev.json()
        assert obs_v2["revision_of"] == obs["public_id"]

        # Revising already-revised v1 fails with 409 DECISION_VERSION_CONFLICT.
        r_dup_rev = client.post(
            f"/api/decisions/manual-prices/{obs['public_id']}/revisions",
            json={
                "kind": "PRICE_OBSERVATION",
                "observed_date": "2026-07-24",
                "price": "120.00",
                "currency": "USD",
                "source_note": "Another edit",
                "reason": "Race",
            },
            headers={"Idempotency-Key": "mp-obs-rev-dup"},
        )
        assert r_dup_rev.status_code == 409
        assert r_dup_rev.json()["error"]["code"] == "DECISION_VERSION_CONFLICT"

        # Withdraw v2 requires ONLY {reason} and copies content fields.
        r_wd = client.post(
            f"/api/decisions/manual-prices/{obs_v2['public_id']}/withdraw",
            json={"reason": "Wrong date"},
            headers={"Idempotency-Key": "mp-obs-wd"},
        )
        assert r_wd.status_code == 201, r_wd.text
        obs_v3 = r_wd.json()
        assert obs_v3["withdrawn"] is True
        assert obs_v3["revision_of"] == obs_v2["public_id"]
        assert Decimal(obs_v3["price"]) == Decimal("119.50")
        assert obs_v3["source_note"] == "Corrected close"

        # Withdrawn row cannot be revised or withdrawn again.
        assert client.post(
            f"/api/decisions/manual-prices/{obs_v3['public_id']}/withdraw",
            json={"reason": "again"},
            headers={"Idempotency-Key": "mp-obs-wd-2"},
        ).status_code == 409

        # Direct DB CHECK constraints verified.
        with sessions() as db:
            imp_row = db.query(DecisionImpulse).filter_by(public_id=imp_id).one()
            # withdrawn=True without revision_of_id fails DB CHECK.
            db.add(
                DecisionManualPrice(
                    user_id=user.id,
                    impulse_id=imp_row.id,
                    kind="PRICE_OBSERVATION",
                    observed_date=date(2026, 7, 24),
                    price=Decimal("10"),
                    currency="USD",
                    source_note="raw",
                    revision_of_id=None,
                    reason="",
                    withdrawn=True,
                    request_id="raw",
                )
            )
            with pytest.raises(IntegrityError):
                db.flush()
            db.rollback()

            # PRICE_OBSERVATION with touch_result fails DB CHECK.
            db.add(
                DecisionManualPrice(
                    user_id=user.id,
                    impulse_id=imp_row.id,
                    kind="PRICE_OBSERVATION",
                    observed_date=date(2026, 7, 24),
                    price=Decimal("10"),
                    currency="USD",
                    touch_result="TOUCHED",
                    source_note="raw",
                    revision_of_id=None,
                    reason="",
                    withdrawn=False,
                    request_id="raw",
                )
            )
            with pytest.raises(IntegrityError):
                db.flush()
            db.rollback()


def test_mirror_sample_threshold_manual_outcomes_trade_candidates_and_readonly_gets(env):
    client, sessions, user, account, pos, trade_event, engine = env
    base_time = datetime(2026, 7, 20, 15, 0, tzinfo=timezone.utc)

    with patch.object(decision_journal_service, "utc_now", return_value=base_time), patch.object(
        decision_read_service, "utc_now", return_value=base_time
    ):
        # Empty mirror.
        empty = client.get("/api/decisions/mirror?symbol=AAPL&market=US").json()
        assert empty["past_impulses"] == []
        assert empty["review_counts"]["reviewed_total"] == 0
        assert empty["review_counts"]["ratios"] is None
        assert empty["price_outcomes"] is None
        assert empty["min_sample_for_ratio"] == 10

        # HK market mirror and trade-candidates indicate unbooked.
        hk_mirror = client.get("/api/decisions/mirror?symbol=0700&market=HK").json()
        assert hk_mirror["related_trades"] == []
        assert hk_mirror["related_trades_note"] == "尚未入账"
        assert client.get("/api/decisions/trade-candidates?market=HK").json() == []

        # Trade candidates return NVDA US trade.
        cands = client.get("/api/decisions/trade-candidates?symbol=nvda&market=US").json()
        assert len(cands) == 1
        assert cands[0]["position_event_public_id"] == trade_event.public_id

        # Create 9 abandoned NVDA impulses -> ratios still None; 10th -> ratios populated!
        imp_ids = []
        for idx in range(10):
            c = client.post(
                "/api/decisions/impulses",
                json=impulse_payload(
                    seen_price={"price": "100.00", "currency": "USD", "source": "IBKR"},
                    backfill={
                        "occurred_at": (base_time - timedelta(days=10, minutes=idx)).isoformat(),
                        "reason": f"sample {idx}",
                    },
                ),
                headers={"Idempotency-Key": f"mir-c-{idx}"},
            ).json()
            imp_ids.append(c["public_id"])
            assert client.post(
                f"/api/decisions/impulses/{c['public_id']}/reviews",
                json={"expected_version": 1, "outcome": "ABANDONED"},
                headers={"Idempotency-Key": f"mir-r-{idx}"},
            ).status_code == 201
            if idx == 8:
                m9 = client.get("/api/decisions/mirror?symbol=NVDA&market=US").json()
                assert m9["review_counts"]["reviewed_total"] == 9
                assert m9["review_counts"]["ratios"] is None

        # Add manual price observation 5 days after impulse 0 (price 110 vs seen 100 -> UP)
        # and a system evaluation row (should NOT appear while capability is disabled).
        assert client.post(
            f"/api/decisions/impulses/{imp_ids[0]}/manual-prices",
            json={
                "kind": "PRICE_OBSERVATION",
                "observed_date": "2026-07-15",
                "price": "110.00",
                "currency": "USD",
                "source_note": "Manual close",
            },
            headers={"Idempotency-Key": "mir-mp-0"},
        ).status_code == 201

        with sessions() as db:
            imp1 = db.query(DecisionImpulse).filter_by(public_id=imp_ids[1]).one()
            db.add(
                DecisionPriceEvaluation(
                    user_id=user.id,
                    impulse_id=imp1.id,
                    impulse_version_no=1,
                    kind="OUTCOME_7D",
                    result="DOWN",
                    reason_code="",
                    algorithm="outcome.v1",
                    evaluation_snapshot={"result": "DOWN"},
                    inputs_hash="hash-outcome-7d",
                    job_run_public_id="job-1",
                )
            )
            db.commit()

        # Assert all GET endpoints execute zero write/lock SQL statements.
        statements: list[str] = []

        def collect(conn, cursor, statement, parameters, context, executemany):
            statements.append(statement)

        event.listen(engine, "before_cursor_execute", collect)
        try:
            m10 = client.get("/api/decisions/mirror?symbol=NVDA&market=US").json()
            client.get("/api/decisions/impulses")
            client.get(f"/api/decisions/impulses/{imp_ids[0]}")
            client.get("/api/decisions/trade-candidates")
            client.get("/api/decisions/weekly/current")
            client.get("/api/decisions/weekly")
            client.get("/api/decisions/improvements")
            client.get("/api/decisions/export")
        finally:
            event.remove(engine, "before_cursor_execute", collect)

        assert all(
            not sql.lstrip().upper().startswith(("INSERT", "UPDATE", "DELETE"))
            and "FOR UPDATE" not in sql.upper()
            for sql in statements
        )

        assert m10["review_counts"]["reviewed_total"] == 10
        assert m10["review_counts"]["ratios"] == {
            "abandoned": 1.0,
            "executed": 0.0,
            "executed_pending_link": 0.0,
        }
        assert len(m10["related_trades"]) == 1
        # Capability disabled: only manual outcome counted, system DOWN excluded.
        assert m10["price_outcomes"] is not None
        out_7d = next(item for item in m10["price_outcomes"] if item["days"] == 7)
        assert out_7d["sample_count"] == 1
        assert out_7d["up"] == 1
        assert out_7d["down"] == 0
        assert out_7d["manual_count"] == 1
        assert out_7d["ratios"] is None

        # When capability is enabled, system evaluation is included alongside manual count.
        with patch.object(decision_read_service, "is_effective_capability_enabled", return_value=True):
            m_enabled = client.get("/api/decisions/mirror?symbol=NVDA&market=US").json()
            out_7d_en = next(item for item in m_enabled["price_outcomes"] if item["days"] == 7)
            assert out_7d_en["sample_count"] == 2
            assert out_7d_en["up"] == 1
            assert out_7d_en["down"] == 1
            assert out_7d_en["manual_count"] == 1


def test_baseline_openapi_includes_decisions_and_excludes_price_evidence():
    app = create_app("JOURNAL_BASELINE")
    openapi = app.openapi()
    paths = openapi["paths"]
    for expected_path in (
        "/api/decisions/impulses",
        "/api/decisions/impulses/{impulse_public_id}",
        "/api/decisions/impulses/{impulse_public_id}/revisions",
        "/api/decisions/impulses/{impulse_public_id}/reviews",
        "/api/decisions/impulses/{impulse_public_id}/withdraw",
        "/api/decisions/impulses/archive-overdue",
        "/api/decisions/impulses/{impulse_public_id}/manual-prices",
        "/api/decisions/manual-prices/{manual_price_public_id}/revisions",
        "/api/decisions/manual-prices/{manual_price_public_id}/withdraw",
        "/api/decisions/trade-candidates",
        "/api/decisions/mirror",
        "/api/decisions/weekly/current",
        "/api/decisions/weekly",
        "/api/decisions/weekly/{weekly_check_public_id}",
        "/api/decisions/weekly/{weekly_check_public_id}/revisions",
        "/api/decisions/weekly/{weekly_check_public_id}/withdraw",
        "/api/decisions/weekly/{weekly_check_public_id}/restore",
        "/api/decisions/improvements",
        "/api/decisions/improvements/{improvement_public_id}/revisions",
        "/api/decisions/improvements/{improvement_public_id}/withdraw",
        "/api/decisions/export",
    ):
        assert expected_path in paths, expected_path
    assert not any(path.startswith("/api/decision-price-evidence") for path in paths)
    schemas = openapi["components"]["schemas"]
    assert "PriceOutcomeSummary" in schemas
    assert "PriceEvaluationOut" in schemas
    assert "DecisionExport" in schemas
    assert "WeeklyCurrentOut" in schemas
    assert "MirrorOut" in schemas
    assert "ImpulseDetail" in schemas
    assert "TradeCandidateOut" in schemas


def test_backfill_picker_minute_and_midnight_edge_cases(env):
    client, sessions, user, *_ = env
    # Switch profile timezone to Asia/Shanghai to verify midnight 00:xx and naive minute inputs.
    with sessions() as db:
        db_user = db.query(User).filter_by(id=user.id).one()
        db_user.timezone = "Asia/Shanghai"
        db.commit()
    user.timezone = "Asia/Shanghai"

    now = datetime(2026, 7, 24, 15, 0, tzinfo=timezone.utc)
    with patch.object(decision_journal_service, "utc_now", return_value=now), patch.object(
        decision_read_service, "utc_now", return_value=now
    ):
        # 1. Naive minute format emitted by DateTimePicker at midnight (00:05 Asia/Shanghai -> 16:05Z previous day).
        r_minute = client.post(
            "/api/decisions/impulses",
            json=impulse_payload(
                trigger_note="",
                intent_note="",
                seen_price=None,
                backfill={"occurred_at": "2026-07-24T00:05", "reason": "盘后补记午夜冲动"},
            ),
            headers={"Idempotency-Key": "bf-shanghai-midnight"},
        )
        assert r_minute.status_code == 201, r_minute.text
        data_minute = r_minute.json()
        assert data_minute["entry_mode"] == "BACKFILL"
        assert data_minute["occurred_at"] == "2026-07-23T16:05:00Z"

        # 2. Untouched ISO UTC initial picker value slightly before now succeeds.
        r_iso = client.post(
            "/api/decisions/impulses",
            json=impulse_payload(
                trigger_note="",
                intent_note="",
                seen_price=None,
                backfill={"occurred_at": "2026-07-24T14:59:30.123Z", "reason": "未改时间直接补记"},
            ),
            headers={"Idempotency-Key": "bf-iso-default"},
        )
        assert r_iso.status_code == 201, r_iso.text

        # 3. Malformed 24:00 hour returns 422 with safe nested loc so frontend pinpoints the field.
        r_bad_hour = client.post(
            "/api/decisions/impulses",
            json=impulse_payload(
                backfill={"occurred_at": "2026-07-24T24:00", "reason": "非法 24 点"},
            ),
            headers={"Idempotency-Key": "bf-bad-24h"},
        )
        assert r_bad_hour.status_code == 422
        assert r_bad_hour.json()["detail"][0]["loc"] == ["body", "backfill", "occurred_at"]
