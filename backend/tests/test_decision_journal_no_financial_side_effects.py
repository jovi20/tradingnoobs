"""Assert ZERO writes/mutations to financial, snapshot, Finhub, and journal tables across all 14 write APIs."""
from __future__ import annotations

from datetime import date, datetime, timezone
from decimal import Decimal
import hashlib
import json
from unittest.mock import patch

import pytest
from fastapi.testclient import TestClient
from sqlalchemy import create_engine
from sqlalchemy.orm import sessionmaker

from database import Base, get_db
from main import create_app
from models import (
    AccountLedgerEntry,
    AccountLedgerEntryType,
    AccountValuationSnapshot,
    AssetMaster,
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
)
from services.auth_service import get_current_user
from services import decision_journal_service, decision_read_service

PROTECTED_MODELS = (
    TradingPosition,
    PositionEvent,
    AccountLedgerEntry,
    AccountValuationSnapshot,
    ResearchExecutionCheck,
    JournalEntry,
)


def _table_digest(db) -> dict[str, tuple[int, str]]:
    result = {}
    for model in PROTECTED_MODELS:
        rows = db.query(model).order_by(model.id.asc()).all()
        serialized = [
            {
                col.name: str(getattr(row, col.name))
                for col in model.__table__.columns
            }
            for row in rows
        ]
        digest = hashlib.sha256(
            json.dumps(serialized, sort_keys=True, separators=(",", ":")).encode("utf-8")
        ).hexdigest()
        result[model.__tablename__] = (len(rows), digest)
    return result


def test_every_decision_write_endpoint_preserves_financial_and_existing_tables(tmp_path):
    engine = create_engine(
        f"sqlite:///{tmp_path / 'side_effects.db'}",
        connect_args={"check_same_thread": False},
    )
    Base.metadata.create_all(engine)
    sessions = sessionmaker(bind=engine, autoflush=False, expire_on_commit=False)

    with sessions() as db:
        user = User(
            email="invariant@example.com",
            email_normalized="invariant@example.com",
            hashed_password="test",
            status="ACTIVE",
            is_active=True,
            role="user",
            timezone="UTC",
        )
        db.add(user)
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
            opened_at=datetime(2026, 7, 20, 10, 0, tzinfo=timezone.utc),
            base_currency="USD",
            cost_basis_method="FIFO",
            quantity_opened=Decimal("10"),
            quantity_closed=Decimal("0"),
        )
        db.add(pos)
        db.flush()
        ev = PositionEvent(
            user_id=user.id,
            position_id=pos.id,
            account_id=account.id,
            instrument_id=inst.id,
            event_type=PositionEventType.OPEN,
            event_time=datetime(2026, 7, 20, 10, 15, tzinfo=timezone.utc),
            sequence_no=1,
            quantity=Decimal("10"),
            price=Decimal("100"),
            currency="USD",
            input_source="MANUAL",
        )
        db.add(ev)
        db.flush()
        db.add(
            AccountLedgerEntry(
                user_id=user.id,
                account_id=account.id,
                position_id=pos.id,
                position_event_id=ev.id,
                entry_type=AccountLedgerEntryType.DEPOSIT,
                occurred_at=datetime(2026, 7, 19, 0, 0, tzinfo=timezone.utc),
                currency="USD",
                amount=Decimal("10000"),
                amount_account_ccy=Decimal("10000"),
                fx_rate_to_account_ccy=Decimal("1"),
                source="MANUAL",
            )
        )
        db.add(
            AccountValuationSnapshot(
                user_id=user.id,
                account_id=account.id,
                amount=Decimal("10000"),
                currency="USD",
                as_of=datetime(2026, 7, 20, 0, 0, tzinfo=timezone.utc),
                source="MANUAL",
                note="baseline",
                request_id="seed",
            )
        )
        db.add(
            ResearchExecutionCheck(
                user_id=user.id,
                source_system="FINHUB",
                brief_id="2026-07-20-morning",
                brief_date="2026-07-20",
                subject_label="NVDA",
                excerpt="Seed excerpt",
                execution_status="FOLLOWED",
                linked_position_public_ids=[pos.public_id],
                checked_at=datetime(2026, 7, 20, 16, 0, tzinfo=timezone.utc),
            )
        )
        db.add(JournalEntry(user_id=user.id, date=date(2026, 7, 20), content="Seed journal"))
        db.commit()
        db.refresh(user)
        db.refresh(ev)

    with sessions() as db:
        baseline = _table_digest(db)

    app = create_app("JOURNAL_BASELINE")

    def override_db():
        with sessions() as db:
            yield db

    app.dependency_overrides[get_db] = override_db
    app.dependency_overrides[get_current_user] = lambda: user

    now = datetime(2026, 7, 22, 12, 0, tzinfo=timezone.utc)
    with TestClient(app) as client, patch.object(decision_journal_service, "utc_now", return_value=now), patch.object(
        decision_read_service, "utc_now", return_value=now
    ):
        def check(step: str, response, expected_status: int):
            assert response.status_code == expected_status, f"{step}: {response.text}"
            with sessions() as db:
                assert _table_digest(db) == baseline, f"{step} mutated protected tables!"
            return response.json()

        # 1. POST /impulses
        imp = check(
            "impulse.create",
            client.post(
                "/api/decisions/impulses",
                json={
                    "contrarian_answer": "WOULD_NOT_BUY",
                    "symbol": "NVDA",
                    "market": "US",
                    "intended_action": "BUY",
                    "trigger_type": "SURGE_CHASE",
                    "backfill": {"occurred_at": "2026-07-20T10:00:00Z", "reason": "seed"},
                },
                headers={"Idempotency-Key": "sf-1"},
            ),
            201,
        )
        # 2. POST /impulses/{id}/revisions
        check(
            "impulse.revise",
            client.post(
                f"/api/decisions/impulses/{imp['public_id']}/revisions",
                json={"expected_version": 1, "reason": "edit", "trigger_note": "note"},
                headers={"Idempotency-Key": "sf-2"},
            ),
            201,
        )
        # 3. POST /impulses/{id}/reviews
        check(
            "impulse.review",
            client.post(
                f"/api/decisions/impulses/{imp['public_id']}/reviews",
                json={
                    "expected_version": 2,
                    "outcome": "EXECUTED",
                    "position_event_public_ids": [ev.public_id],
                },
                headers={"Idempotency-Key": "sf-3"},
            ),
            201,
        )
        # 4. POST /impulses/{id}/manual-prices
        mp = check(
            "manual_price.create",
            client.post(
                f"/api/decisions/impulses/{imp['public_id']}/manual-prices",
                json={
                    "kind": "PRICE_OBSERVATION",
                    "observed_date": "2026-07-22",
                    "price": "105.00",
                    "currency": "USD",
                    "source_note": "Broker",
                },
                headers={"Idempotency-Key": "sf-4"},
            ),
            201,
        )
        # 5. POST /manual-prices/{id}/revisions
        mp2 = check(
            "manual_price.revise",
            client.post(
                f"/api/decisions/manual-prices/{mp['public_id']}/revisions",
                json={
                    "kind": "PRICE_OBSERVATION",
                    "observed_date": "2026-07-22",
                    "price": "106.00",
                    "currency": "USD",
                    "source_note": "Broker",
                    "reason": "fix",
                },
                headers={"Idempotency-Key": "sf-5"},
            ),
            201,
        )
        # 6. POST /manual-prices/{id}/withdraw
        check(
            "manual_price.withdraw",
            client.post(
                f"/api/decisions/manual-prices/{mp2['public_id']}/withdraw",
                json={"reason": "drop"},
                headers={"Idempotency-Key": "sf-6"},
            ),
            201,
        )
        # 7. POST /impulses/{id}/withdraw
        check(
            "impulse.withdraw",
            client.post(
                f"/api/decisions/impulses/{imp['public_id']}/withdraw",
                json={"expected_version": 3, "reason": "withdraw"},
                headers={"Idempotency-Key": "sf-7"},
            ),
            201,
        )
        # 8. POST /impulses/archive-overdue
        check(
            "impulse.create_overdue",
            client.post(
                "/api/decisions/impulses",
                json={
                    "contrarian_answer": "UNSURE",
                    "symbol": "NVDA",
                    "market": "US",
                    "intended_action": "BUY",
                    "trigger_type": "NEWS",
                    "backfill": {"occurred_at": "2026-07-10T10:00:00Z", "reason": "old"},
                },
                headers={"Idempotency-Key": "sf-8a"},
            ),
            201,
        )
        check(
            "impulse.archive_overdue",
            client.post(
                "/api/decisions/impulses/archive-overdue",
                json={"week_start": "2026-07-20"},
                headers={"Idempotency-Key": "sf-8"},
            ),
            200,
        )
        # 9. POST /weekly
        wk = check(
            "weekly.create",
            client.post(
                "/api/decisions/weekly",
                json={
                    "week_start": "2026-07-20",
                    "mode": "FULL",
                    "went_well": "good",
                    "recurring_issue": "none",
                    "improvement": {"action": "REPLACE", "text": "Stay disciplined"},
                },
                headers={"Idempotency-Key": "sf-9"},
            ),
            201,
        )
        impr_id = wk["current"]["improvement_public_id"]
        # 10. POST /weekly/{id}/revisions
        check(
            "weekly.revise",
            client.post(
                f"/api/decisions/weekly/{wk['public_id']}/revisions",
                json={
                    "expected_version": 1,
                    "mode": "FULL",
                    "went_well": "better",
                    "recurring_issue": "none",
                    "improvement": {"action": "KEEP"},
                    "reason": "update",
                },
                headers={"Idempotency-Key": "sf-10"},
            ),
            201,
        )
        # 11. POST /weekly/{id}/withdraw
        check(
            "weekly.withdraw",
            client.post(
                f"/api/decisions/weekly/{wk['public_id']}/withdraw",
                json={"expected_version": 2, "reason": "undo"},
                headers={"Idempotency-Key": "sf-11"},
            ),
            201,
        )
        # 12. POST /weekly/{id}/restore
        check(
            "weekly.restore",
            client.post(
                f"/api/decisions/weekly/{wk['public_id']}/restore",
                json={"expected_version": 3, "reason": "restore"},
                headers={"Idempotency-Key": "sf-12"},
            ),
            201,
        )
        # 13. POST /improvements/{id}/revisions
        check(
            "improvement.revise",
            client.post(
                f"/api/decisions/improvements/{impr_id}/revisions",
                json={"expected_version": 1, "text": "Stay very disciplined", "reason": "clarify"},
                headers={"Idempotency-Key": "sf-13"},
            ),
            201,
        )
        # 14. POST /improvements/{id}/withdraw
        check(
            "improvement.withdraw",
            client.post(
                f"/api/decisions/improvements/{impr_id}/withdraw",
                json={"expected_version": 2, "reason": "retire"},
                headers={"Idempotency-Key": "sf-14"},
            ),
            201,
        )

    engine.dispose()
