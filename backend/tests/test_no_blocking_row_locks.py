"""Regression guards against event-loop / row-lock deadlocks on single-worker deployments."""
from __future__ import annotations

import inspect
from unittest.mock import patch

from fastapi.testclient import TestClient
from sqlalchemy import create_engine
from sqlalchemy.orm import sessionmaker
from sqlalchemy.pool import StaticPool

from database import Base, get_db
from main import create_app
from models import TradingAccount, User
from routers import accounts, auth, daily, import_sessions, journal, positions, settings, strategies, transactions
from services.auth_service import get_current_user


def test_sync_sqlalchemy_handlers_are_not_coroutines():
    """Synchronous SQLAlchemy routes and auth dependency must run in worker threads, not the asyncio loop."""
    sync_handlers = [
        get_current_user,
        accounts.list_accounts,
        accounts.create_account,
        accounts.get_account,
        accounts.update_account,
        accounts.delete_account,
        accounts.reverse_opening_balance,
        transactions.list_transactions,
        transactions.create_transaction,
        transactions.reverse_transaction,
        positions.list_positions,
        positions.get_position,
        positions.create_position,
        import_sessions.confirm_generic_import,
        import_sessions.get_generic_import_session,
        auth.get_me,
        auth.update_me,
        strategies.get_strategies,
        journal.get_entries_by_date,
        daily.get_daily_summaries,
        settings.get_settings,
    ]
    for handler in sync_handlers:
        assert not inspect.iscoroutinefunction(handler), (
            f"{handler.__module__}.{handler.__qualname__} uses sync SQLAlchemy and must be a plain def"
        )


def test_account_and_transaction_reads_do_not_acquire_write_row_locks():
    """GET /api/accounts/{id} and GET /api/accounts/{id}/transactions must stay lock-free and owner-scoped."""
    engine = create_engine(
        "sqlite://",
        connect_args={"check_same_thread": False},
        poolclass=StaticPool,
    )
    Base.metadata.create_all(engine)
    SessionLocal = sessionmaker(autocommit=False, autoflush=False, bind=engine)

    with SessionLocal() as db:
        owner = User(
            email="owner@example.com",
            email_normalized="owner@example.com",
            hashed_password="hash",
            timezone="Asia/Shanghai",
            status="ACTIVE",
            is_active=True,
        )
        other = User(
            email="other@example.com",
            email_normalized="other@example.com",
            hashed_password="hash",
            timezone="Asia/Shanghai",
            status="ACTIVE",
            is_active=True,
        )
        db.add_all([owner, other])
        db.flush()
        account = TradingAccount(
            user_id=owner.id,
            name="IBKR",
            broker="IBKR",
            account_type="Spot",
            currency="USD",
        )
        db.add(account)
        db.commit()
        owner_id = owner.id
        other_id = other.id
        account_public_id = account.public_id

    app = create_app()
    active_user_id = {"id": owner_id}

    def override_db():
        db = SessionLocal()
        try:
            yield db
        finally:
            db.close()

    def override_user():
        with SessionLocal() as db:
            return db.get(User, active_user_id["id"])

    app.dependency_overrides[get_db] = override_db
    app.dependency_overrides[get_current_user] = override_user

    try:
        with (
            patch.object(accounts, "lock_owned_account", side_effect=AssertionError("GET account must not lock row")),
            patch.object(transactions, "lock_owned_account", side_effect=AssertionError("GET transactions must not lock row")),
            TestClient(app) as client,
        ):
            acc_res = client.get(f"/api/accounts/{account_public_id}")
            assert acc_res.status_code == 200
            assert acc_res.json()["public_id"] == account_public_id

            tx_res = client.get(f"/api/accounts/{account_public_id}/transactions")
            assert tx_res.status_code == 200
            assert tx_res.json() == []

            active_user_id["id"] = other_id
            assert client.get(f"/api/accounts/{account_public_id}").status_code == 404
            assert client.get(f"/api/accounts/{account_public_id}/transactions").status_code == 404
    finally:
        engine.dispose()
