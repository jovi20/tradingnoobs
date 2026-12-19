"""Trade link owner-chain, REVERSAL/VOID exclusion, carry-over, and _active_trade_events equivalence tests."""
from __future__ import annotations

from datetime import datetime, timedelta, timezone
from decimal import Decimal
from unittest.mock import patch

import pytest
from fastapi.testclient import TestClient
from sqlalchemy import create_engine, text
from sqlalchemy.orm import sessionmaker

from database import Base, get_db
from main import create_app
from models import (
    AssetMaster,
    DecisionImpulse,
    DecisionImpulseTradeLink,
    DecisionImpulseVersion,
    IdempotencyKey,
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
from services.trading_position_write_service import _active_trade_events


@pytest.fixture
def env(tmp_path):
    engine = create_engine(
        f"sqlite:///{tmp_path / 'links.db'}",
        connect_args={"check_same_thread": False},
    )
    Base.metadata.create_all(engine)
    sessions = sessionmaker(bind=engine, autoflush=False, expire_on_commit=False)

    with sessions() as db:
        owner = User(
            email="owner@example.com",
            email_normalized="owner@example.com",
            hashed_password="test",
            status="ACTIVE",
            is_active=True,
            role="user",
            timezone="UTC",
        )
        foreign = User(
            email="foreign@example.com",
            email_normalized="foreign@example.com",
            hashed_password="test",
            status="ACTIVE",
            is_active=True,
            role="user",
            timezone="UTC",
        )
        db.add_all([owner, foreign])
        db.flush()

        owner_acct = TradingAccount(user_id=owner.id, name="Owner", broker="IBKR", currency="USD", is_active=True)
        foreign_acct = TradingAccount(user_id=foreign.id, name="Foreign", broker="IBKR", currency="USD", is_active=True)
        db.add_all([owner_acct, foreign_acct])
        db.flush()

        a_nvda = AssetMaster(
            canonical_code="US:NVDA",
            display_symbol="NVDA",
            name="NVIDIA",
            asset_type="STOCK",
            quote_currency="USD",
            country_code="US",
            status="ACTIVE",
            metadata_json={"journal_identity_v1": {"market": "US"}},
        )
        a_aapl = AssetMaster(
            canonical_code="US:AAPL",
            display_symbol="AAPL",
            name="Apple",
            asset_type="STOCK",
            quote_currency="USD",
            country_code="US",
            status="ACTIVE",
            metadata_json={"journal_identity_v1": {"market": "US"}},
        )
        db.add_all([a_nvda, a_aapl])
        db.flush()

        inst_nvda = TradeInstrument(
            asset_id=a_nvda.id,
            instrument_type=TradeInstrumentType.SPOT,
            display_name="NVDA",
            contract_symbol="NVDA",
            status="ACTIVE",
        )
        inst_aapl = TradeInstrument(
            asset_id=a_aapl.id,
            instrument_type=TradeInstrumentType.SPOT,
            display_name="AAPL",
            contract_symbol="AAPL",
            status="ACTIVE",
        )
        db.add_all([inst_nvda, inst_aapl])
        db.flush()
        db.commit()
        for row in (owner, foreign, owner_acct, foreign_acct, inst_nvda, inst_aapl):
            db.refresh(row)

    app = create_app("JOURNAL_BASELINE")

    def override_db():
        with sessions() as db:
            yield db

    app.dependency_overrides[get_db] = override_db
    app.dependency_overrides[get_current_user] = lambda: owner
    with TestClient(app) as client:
        yield client, sessions, owner, foreign, owner_acct, foreign_acct, inst_nvda, inst_aapl
    engine.dispose()


def _make_position(db, *, user, account, instrument, status=TradingPositionStatus.OPEN, deleted_at=None, opened_at=None):
    pos = TradingPosition(
        user_id=user.id,
        account_id=account.id,
        instrument_id=instrument.id,
        status=status,
        side=TradingPositionSide.LONG,
        opened_at=opened_at or datetime(2026, 7, 20, 12, 0, tzinfo=timezone.utc),
        base_currency="USD",
        cost_basis_method="FIFO",
        quantity_opened=Decimal("10"),
        quantity_closed=Decimal("0"),
        financially_open=(status == TradingPositionStatus.OPEN and deleted_at is None),
        deleted_at=deleted_at,
    )
    db.add(pos)
    db.flush()
    return pos


def _make_event(
    db,
    *,
    user,
    account,
    position,
    instrument,
    event_type=PositionEventType.OPEN,
    event_time=None,
    sequence_no=1,
    reverses_event_id=None,
):
    ev = PositionEvent(
        user_id=user.id,
        position_id=position.id,
        account_id=account.id,
        instrument_id=instrument.id,
        event_type=event_type,
        event_time=event_time or datetime(2026, 7, 20, 12, 30, tzinfo=timezone.utc),
        sequence_no=sequence_no,
        quantity=Decimal("10"),
        price=Decimal("100"),
        currency="USD",
        input_source="MANUAL",
        reverses_event_id=reverses_event_id,
    )
    db.add(ev)
    db.flush()
    return ev


def test_full_owner_chain_fail_closed_before_idempotency(env):
    client, sessions, owner, foreign, owner_acct, foreign_acct, inst_nvda, inst_aapl = env
    t0 = datetime(2026, 7, 20, 12, 0, tzinfo=timezone.utc)
    now = datetime(2026, 7, 21, 12, 0, tzinfo=timezone.utc)

    with sessions() as db:
        foreign_pos = _make_position(db, user=foreign, account=foreign_acct, instrument=inst_nvda)
        foreign_ev = _make_event(db, user=foreign, account=foreign_acct, position=foreign_pos, instrument=inst_nvda)

        # Corrupted 1: own event attached to foreign position.
        own_ev_foreign_pos = _make_event(
            db,
            user=owner,
            account=foreign_acct,
            position=foreign_pos,
            instrument=inst_nvda,
            sequence_no=2,
        )

        # Corrupted 2: own event & position, mismatched instrument_id.
        own_pos_mismatch_inst = _make_position(db, user=owner, account=owner_acct, instrument=inst_nvda)
        own_ev_mismatch_inst = _make_event(
            db,
            user=owner,
            account=owner_acct,
            position=own_pos_mismatch_inst,
            instrument=inst_aapl,
            sequence_no=1,
        )

        # Corrupted 3: own event & position pointing to foreign account.
        own_pos_foreign_acct = _make_position(db, user=owner, account=foreign_acct, instrument=inst_aapl)
        own_ev_foreign_acct = _make_event(
            db,
            user=owner,
            account=foreign_acct,
            position=own_pos_foreign_acct,
            instrument=inst_aapl,
            sequence_no=1,
        )
        db.commit()
        bad_event_ids = (
            foreign_ev.public_id,
            own_ev_foreign_pos.public_id,
            own_ev_mismatch_inst.public_id,
            own_ev_foreign_acct.public_id,
            "totally-unknown-event",
        )

    with patch.object(decision_journal_service, "utc_now", return_value=now), patch.object(
        decision_read_service, "utc_now", return_value=now
    ):
        imp = client.post(
            "/api/decisions/impulses",
            json={
                "contrarian_answer": "UNSURE",
                "symbol": "NVDA",
                "market": "US",
                "intended_action": "BUY",
                "trigger_type": "NEWS",
                "backfill": {"occurred_at": t0.isoformat(), "reason": "seed"},
            },
            headers={"Idempotency-Key": "chain-seed"},
        ).json()

        with sessions() as db:
            idem_before = db.query(IdempotencyKey).count()
            vers_before = db.query(DecisionImpulseVersion).count()
            links_before = db.query(DecisionImpulseTradeLink).count()

        for idx, bad_id in enumerate(bad_event_ids):
            res = client.post(
                f"/api/decisions/impulses/{imp['public_id']}/reviews",
                json={
                    "expected_version": 1,
                    "outcome": "EXECUTED",
                    "position_event_public_ids": [bad_id],
                },
                headers={"Idempotency-Key": f"bad-chain-{idx}"},
            )
            assert res.status_code == 404, f"{bad_id}: {res.text}"
            assert res.json()["error"]["code"] == "DECISION_LINK_TARGET_NOT_FOUND"

        with sessions() as db:
            assert db.query(IdempotencyKey).count() == idem_before
            assert db.query(DecisionImpulseVersion).count() == vers_before
            assert db.query(DecisionImpulseTradeLink).count() == links_before


def test_reversal_void_time_tolerance_symbol_mismatch_and_link_inheritance(env):
    client, sessions, owner, foreign, owner_acct, foreign_acct, inst_nvda, inst_aapl = env
    t0 = datetime(2026, 7, 20, 12, 0, tzinfo=timezone.utc)
    now = datetime(2026, 7, 21, 12, 0, tzinfo=timezone.utc)

    with sessions() as db:
        pos_active = _make_position(db, user=owner, account=owner_acct, instrument=inst_nvda)
        ev_open = _make_event(
            db,
            user=owner,
            account=owner_acct,
            position=pos_active,
            instrument=inst_nvda,
            event_type=PositionEventType.OPEN,
            event_time=t0 - timedelta(minutes=4),  # within 5-minute tolerance!
            sequence_no=1,
        )
        ev_too_early = _make_event(
            db,
            user=owner,
            account=owner_acct,
            position=pos_active,
            instrument=inst_nvda,
            event_type=PositionEventType.ADD,
            event_time=t0 - timedelta(minutes=6),  # earlier than occurred_at - 5m
            sequence_no=2,
        )
        ev_add_reversed = _make_event(
            db,
            user=owner,
            account=owner_acct,
            position=pos_active,
            instrument=inst_nvda,
            event_type=PositionEventType.ADD,
            event_time=t0 + timedelta(minutes=10),
            sequence_no=3,
        )
        _make_event(
            db,
            user=owner,
            account=owner_acct,
            position=pos_active,
            instrument=inst_nvda,
            event_type=PositionEventType.REVERSAL,
            event_time=t0 + timedelta(minutes=15),
            sequence_no=4,
            reverses_event_id=ev_add_reversed.id,
        )
        ev_div = _make_event(
            db,
            user=owner,
            account=owner_acct,
            position=pos_active,
            instrument=inst_nvda,
            event_type=PositionEventType.DIVIDEND,
            event_time=t0 + timedelta(minutes=20),
            sequence_no=5,
        )

        pos_void = _make_position(
            db,
            user=owner,
            account=owner_acct,
            instrument=inst_nvda,
            status=TradingPositionStatus.VOID,
        )
        ev_void = _make_event(
            db,
            user=owner,
            account=owner_acct,
            position=pos_void,
            instrument=inst_nvda,
            event_time=t0 + timedelta(minutes=30),
            sequence_no=1,
        )

        pos_aapl = _make_position(db, user=owner, account=owner_acct, instrument=inst_aapl)
        ev_aapl = _make_event(
            db,
            user=owner,
            account=owner_acct,
            position=pos_aapl,
            instrument=inst_aapl,
            event_time=t0 + timedelta(minutes=25),
            sequence_no=1,
        )
        db.commit()
        ids = {
            "open": ev_open.public_id,
            "open_id": ev_open.id,
            "pos_active_id": pos_active.id,
            "early": ev_too_early.public_id,
            "reversed": ev_add_reversed.public_id,
            "div": ev_div.public_id,
            "void": ev_void.public_id,
            "aapl": ev_aapl.public_id,
        }

    with patch.object(decision_journal_service, "utc_now", return_value=now), patch.object(
        decision_read_service, "utc_now", return_value=now
    ):
        imp = client.post(
            "/api/decisions/impulses",
            json={
                "contrarian_answer": "WOULD_NOT_BUY",
                "symbol": "NVDA",
                "market": "US",
                "intended_action": "BUY",
                "trigger_type": "SURGE_CHASE",
                "backfill": {"occurred_at": t0.isoformat(), "reason": "seed"},
            },
            headers={"Idempotency-Key": "lk-seed"},
        ).json()
        imp_id = imp["public_id"]

        # Reversed event -> 409 DECISION_LINK_TARGET_INACTIVE
        r_rev = client.post(
            f"/api/decisions/impulses/{imp_id}/reviews",
            json={"expected_version": 1, "outcome": "EXECUTED", "position_event_public_ids": [ids["reversed"]]},
            headers={"Idempotency-Key": "lk-rev"},
        )
        assert r_rev.status_code == 409
        assert r_rev.json()["error"]["code"] == "DECISION_LINK_TARGET_INACTIVE"

        # Void position event -> 409 DECISION_LINK_TARGET_INACTIVE
        r_void = client.post(
            f"/api/decisions/impulses/{imp_id}/reviews",
            json={"expected_version": 1, "outcome": "EXECUTED", "position_event_public_ids": [ids["void"]]},
            headers={"Idempotency-Key": "lk-void"},
        )
        assert r_void.status_code == 409
        assert r_void.json()["error"]["code"] == "DECISION_LINK_TARGET_INACTIVE"

        # Non-trade event (DIVIDEND) -> 422
        r_div = client.post(
            f"/api/decisions/impulses/{imp_id}/reviews",
            json={"expected_version": 1, "outcome": "EXECUTED", "position_event_public_ids": [ids["div"]]},
            headers={"Idempotency-Key": "lk-div"},
        )
        assert r_div.status_code == 422

        # Event earlier than occurred_at - 5m -> 422
        r_early = client.post(
            f"/api/decisions/impulses/{imp_id}/reviews",
            json={"expected_version": 1, "outcome": "EXECUTED", "position_event_public_ids": [ids["early"]]},
            headers={"Idempotency-Key": "lk-early"},
        )
        assert r_early.status_code == 422

        # Link active NVDA event (within 5m tolerance) + AAPL event (symbol_matches=False, allowed!).
        r_ok = client.post(
            f"/api/decisions/impulses/{imp_id}/reviews",
            json={
                "expected_version": 1,
                "outcome": "EXECUTED",
                "position_event_public_ids": [ids["open"], ids["aapl"]],
            },
            headers={"Idempotency-Key": "lk-ok"},
        )
        assert r_ok.status_code == 201, r_ok.text
        links_out = {item["position_event_public_id"]: item for item in r_ok.json()["current"]["links"]}
        assert links_out[ids["open"]]["active"] is True
        assert links_out[ids["open"]]["symbol_matches"] is True
        assert links_out[ids["aapl"]]["active"] is True
        assert links_out[ids["aapl"]]["symbol_matches"] is False

        # Now reverse ev_open and drop AAPL link -> carry over the now-inactive ev_open link!
        with sessions() as db:
            db.add(
                PositionEvent(
                    user_id=owner.id,
                    position_id=ids["pos_active_id"],
                    account_id=owner_acct.id,
                    instrument_id=inst_nvda.id,
                    event_type=PositionEventType.REVERSAL,
                    event_time=t0 + timedelta(hours=1),
                    sequence_no=6,
                    quantity=Decimal("10"),
                    price=Decimal("100"),
                    currency="USD",
                    input_source="MANUAL",
                    reverses_event_id=ids["open_id"],
                )
            )
            db.commit()

        # Revising review to keep ONLY the already-linked (now reversed) event is allowed as history!
        r_carry = client.post(
            f"/api/decisions/impulses/{imp_id}/reviews",
            json={
                "expected_version": 2,
                "outcome": "EXECUTED",
                "position_event_public_ids": [ids["open"]],
                "reason": "Remove wrong AAPL link, retain reversed NVDA link for audit",
            },
            headers={"Idempotency-Key": "lk-carry"},
        )
        assert r_carry.status_code == 201, r_carry.text
        carried = r_carry.json()
        assert carried["display_state"] == "EXECUTED_LINK_INACTIVE"
        assert carried["current"]["links"][0]["active"] is False
        assert carried["current"]["links"][0]["inactive_reason"] == "REVERSED"

        # Mirror must NOT count EXECUTED_LINK_INACTIVE in executed or reviewed_total!
        mirror = client.get("/api/decisions/mirror?symbol=NVDA&market=US").json()
        assert mirror["review_counts"]["executed"] == 0
        assert mirror["review_counts"]["executed_link_inactive"] == 1
        assert mirror["review_counts"]["reviewed_total"] == 0

        # REVISE and WITHDRAW copy links verbatim (including inactive links).
        r_revise = client.post(
            f"/api/decisions/impulses/{imp_id}/revisions",
            json={"expected_version": 3, "reason": "add note", "intent_note": "kept link"},
            headers={"Idempotency-Key": "lk-revise"},
        )
        assert r_revise.status_code == 201
        assert len(r_revise.json()["current"]["links"]) == 1
        assert r_revise.json()["current"]["links"][0]["active"] is False

        r_wd = client.post(
            f"/api/decisions/impulses/{imp_id}/withdraw",
            json={"expected_version": 4, "reason": "withdraw keeps links"},
            headers={"Idempotency-Key": "lk-wd"},
        )
        assert r_wd.status_code == 201
        assert len(r_wd.json()["current"]["links"]) == 1


def test_active_trade_events_sql_matches_trading_position_write_service_exactly(env):
    _, sessions, owner, foreign, owner_acct, foreign_acct, inst_nvda, inst_aapl = env
    t0 = datetime(2026, 7, 20, 12, 0, tzinfo=timezone.utc)

    with sessions() as db:
        # 1. Active OPEN position with OPEN, ADD (reversed), ADD (active), REDUCE, DIVIDEND
        p1 = _make_position(db, user=owner, account=owner_acct, instrument=inst_nvda, opened_at=t0)
        e1_open = _make_event(db, user=owner, account=owner_acct, position=p1, instrument=inst_nvda, event_type=PositionEventType.OPEN, sequence_no=1, event_time=t0)
        e1_add_rev = _make_event(db, user=owner, account=owner_acct, position=p1, instrument=inst_nvda, event_type=PositionEventType.ADD, sequence_no=2, event_time=t0 + timedelta(minutes=1))
        _make_event(db, user=owner, account=owner_acct, position=p1, instrument=inst_nvda, event_type=PositionEventType.REVERSAL, sequence_no=3, event_time=t0 + timedelta(minutes=2), reverses_event_id=e1_add_rev.id)
        e1_add_ok = _make_event(db, user=owner, account=owner_acct, position=p1, instrument=inst_nvda, event_type=PositionEventType.ADD, sequence_no=4, event_time=t0 + timedelta(minutes=3))
        e1_red = _make_event(db, user=owner, account=owner_acct, position=p1, instrument=inst_nvda, event_type=PositionEventType.REDUCE, sequence_no=5, event_time=t0 + timedelta(minutes=4))
        _make_event(db, user=owner, account=owner_acct, position=p1, instrument=inst_nvda, event_type=PositionEventType.DIVIDEND, sequence_no=6, event_time=t0 + timedelta(minutes=5))

        # 2. CLOSED position (still active trade events!)
        p2 = _make_position(db, user=owner, account=owner_acct, instrument=inst_aapl, status=TradingPositionStatus.CLOSED, opened_at=t0)
        e2_open = _make_event(db, user=owner, account=owner_acct, position=p2, instrument=inst_aapl, event_type=PositionEventType.OPEN, sequence_no=1, event_time=t0)
        e2_close = _make_event(db, user=owner, account=owner_acct, position=p2, instrument=inst_aapl, event_type=PositionEventType.CLOSE, sequence_no=2, event_time=t0 + timedelta(hours=1))

        # 3. VOID position (must be excluded)
        p3 = _make_position(db, user=owner, account=owner_acct, instrument=inst_nvda, status=TradingPositionStatus.VOID, opened_at=t0)
        _make_event(db, user=owner, account=owner_acct, position=p3, instrument=inst_nvda, event_type=PositionEventType.OPEN, sequence_no=1, event_time=t0)

        # 4. Soft-deleted position (must be excluded)
        p4 = _make_position(db, user=owner, account=owner_acct, instrument=inst_aapl, status=TradingPositionStatus.CLOSED, deleted_at=t0 + timedelta(hours=2), opened_at=t0)
        _make_event(db, user=owner, account=owner_acct, position=p4, instrument=inst_aapl, event_type=PositionEventType.OPEN, sequence_no=1, event_time=t0)

        # 5. Foreign user's active position (must be excluded)
        p_foreign = _make_position(db, user=foreign, account=foreign_acct, instrument=inst_nvda, opened_at=t0)
        _make_event(db, user=foreign, account=foreign_acct, position=p_foreign, instrument=inst_nvda, event_type=PositionEventType.OPEN, sequence_no=1, event_time=t0)

        # 6. Corrupted event with mismatched instrument_id (must be excluded)
        _make_event(db, user=owner, account=owner_acct, position=p1, instrument=inst_aapl, event_type=PositionEventType.ADD, sequence_no=7, event_time=t0 + timedelta(minutes=6))

        db.commit()

        # Reference set using trading_position_write_service._active_trade_events + owner checks
        owned_positions = (
            db.query(TradingPosition)
            .join(TradingAccount, TradingPosition.account_id == TradingAccount.id)
            .filter(
                TradingPosition.user_id == owner.id,
                TradingAccount.user_id == owner.id,
                TradingPosition.status != TradingPositionStatus.VOID,
                TradingPosition.deleted_at.is_(None),
            )
            .all()
        )
        expected_ids = {
            ev.id
            for pos in owned_positions
            for ev in _active_trade_events(db, pos)
            if ev.user_id == owner.id
            and ev.account_id == pos.account_id
            and ev.instrument_id == pos.instrument_id
        }
        sql_ids = {
            row[0].id
            for row in decision_read_service.active_trade_events_query(db, user_id=owner.id).all()
        }
        assert sql_ids == expected_ids
        assert sql_ids == {e1_open.id, e1_add_ok.id, e1_red.id, e2_open.id, e2_close.id}
