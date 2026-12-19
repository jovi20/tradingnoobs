from datetime import datetime, timedelta, timezone
from decimal import Decimal
import hashlib
import json

import pytest
from fastapi.testclient import TestClient
from sqlalchemy import create_engine, event
from sqlalchemy.orm import sessionmaker

from database import Base, get_db
from main import create_app
from models import AccountValuationSnapshot, AccountLedgerEntry, IdempotencyKey, PositionEvent, TradingAccount, TradingPosition, User
from services.auth_service import get_current_user


@pytest.fixture
def env(tmp_path):
    engine = create_engine(f"sqlite:///{tmp_path / 'valuations.db'}", connect_args={'check_same_thread': False})
    Base.metadata.create_all(engine)
    sessions = sessionmaker(bind=engine, autoflush=False)
    with sessions() as db:
        user = User(email='valuation@example.com', email_normalized='valuation@example.com', hashed_password='test', status='ACTIVE', is_active=True, role='user', timezone='Asia/Shanghai')
        db.add(user); db.flush()
        accounts = [TradingAccount(user_id=user.id, name=name, broker=name, currency='USD', is_active=True) for name in ('IBKR', 'Binance', 'Kraken')]
        db.add_all(accounts); db.commit()
        for row in [user, *accounts]: db.refresh(row); db.expunge(row)
    app = create_app('JOURNAL_BASELINE')
    def database():
        with sessions() as db: yield db
    app.dependency_overrides[get_db] = database
    app.dependency_overrides[get_current_user] = lambda: user
    with TestClient(app) as client:
        yield client, sessions, user, accounts, engine
    engine.dispose()


def payload(**kw):
    return dict(amount='12345.12345678', currency='USD', as_of='2026-01-01T10:00:00', note='Platform NAV', **kw)


def create(client, account, data=None, key='first'):
    return client.post(f'/api/account-valuations/accounts/{account.public_id}', json=data or payload(), headers={'Idempotency-Key': key})


def test_save_reload_revision_idempotency_and_no_financial_writes(env):
    client, sessions, user, accounts, engine = env
    response = create(client, accounts[0]); assert response.status_code == 201, response.text
    original = response.json()
    assert Decimal(original['amount']) == Decimal('12345.12345678')
    assert original['as_of'] == '2026-01-01T02:00:00Z'
    assert create(client, accounts[0]).json() == original
    changed = payload(); changed['amount'] = '99'
    assert create(client, accounts[0], changed).status_code == 409
    assert create(client, accounts[0], key='different-key-same-time').status_code == 409
    revision = changed | {'reason': 'Corrected platform NAV'}
    url = f"/api/account-valuations/{original['public_id']}/revisions"
    saved = client.post(url, json=revision, headers={'Idempotency-Key': 'revision'})
    assert saved.status_code == 201, saved.text
    assert saved.json()['revision_of'] == original['public_id']
    assert client.post(url, json=revision, headers={'Idempotency-Key': 'revision'}).json() == saved.json()
    assert client.post(url, json=revision, headers={'Idempotency-Key': 'revision-2'}).status_code == 409
    history = client.get(f'/api/account-valuations/accounts/{accounts[0].public_id}').json()
    assert len(history) == 2
    assert next(row for row in history if row['public_id'] == original['public_id'])['superseded_by'] == saved.json()['public_id']
    assert client.get('/api/account-valuations').json()['accounts'][0]['latest']['public_id'] == saved.json()['public_id']
    with sessions() as db:
        assert db.query(AccountValuationSnapshot).count() == 2
        assert db.query(AccountValuationSnapshot).filter_by(public_id=original['public_id']).one().request_id == response.headers['X-Request-ID']
        assert db.query(IdempotencyKey).count() == 2
        assert all(row.expires_at is None for row in db.query(IdempotencyKey))
        for model in (AccountLedgerEntry, PositionEvent, TradingPosition): assert db.query(model).count() == 0
        assert db.get(TradingAccount, accounts[0].id).hard_delete_eligible is False
        row = db.query(AccountValuationSnapshot).first(); row.amount = Decimal('0')
        with pytest.raises(ValueError, match='append-only'): db.flush()
        db.rollback()
        db.delete(db.query(AccountValuationSnapshot).first())
        with pytest.raises(ValueError, match='append-only'): db.flush()


@pytest.mark.parametrize('changes', [
    {'amount': 'NaN'}, {'amount': 'Infinity'}, {'amount': '1000000000000'},
    {'amount': '0.123456789'}, {'currency': 'BTC'}, {'currency': 'CNY'},
    {'as_of': '2999-01-01T00:00:00Z'}, {'source': 'BROKER_SYNC'}, {'note': 'x' * 1001},
])
def test_invalid_observations_roll_back(env, changes):
    client, sessions, _, accounts, _ = env
    response = create(client, accounts[0], payload() | changes)
    assert response.status_code == 422, response.text
    with sessions() as db:
        assert db.query(AccountValuationSnapshot).count() == 0
        assert db.query(IdempotencyKey).count() == 0
        assert db.get(TradingAccount, accounts[0].id).hard_delete_eligible is True


def test_currency_subtotals_missing_stale_zero_and_negative_without_get_writes(env):
    client, sessions, _, accounts, engine = env
    now = datetime.now(timezone.utc)
    assert create(client, accounts[0], payload() | {'amount': '-10.25', 'as_of': (now - timedelta(days=8)).isoformat()}).status_code == 201
    assert create(client, accounts[1], payload() | {'amount': '0', 'currency': 'USDT', 'as_of': (now - timedelta(hours=1)).isoformat()}, key='two').status_code == 201
    statements = []
    def collect(conn, cursor, statement, parameters, context, executemany): statements.append(statement)
    event.listen(engine, 'before_cursor_execute', collect)
    overview = client.get('/api/account-valuations').json()
    exported = client.get('/api/account-valuations/export').json()
    client.get(f'/api/account-valuations/accounts/{accounts[0].public_id}')
    event.remove(engine, 'before_cursor_execute', collect)
    assert all(not sql.lstrip().upper().startswith(('UPDATE', 'INSERT', 'DELETE')) for sql in statements)
    assert overview['missing_account_count'] == 1 and overview['stale_account_count'] == 1
    assert {s['currency']: Decimal(s['amount']) for s in overview['subtotals']} == {'USD': Decimal('-10.25'), 'USDT': Decimal('0')}
    assert 'total' not in overview and 'pnl' not in overview
    assert exported['snapshot_count'] == 2
    checked = {k: exported[k] for k in ('accounts', 'snapshots')}
    assert exported['sha256'] == hashlib.sha256(json.dumps(checked, sort_keys=True, ensure_ascii=False, separators=(',', ':')).encode()).hexdigest()


def test_same_currency_mixed_times_latest_and_archive(env):
    client, sessions, _, accounts, _ = env
    original = create(client, accounts[0]).json()
    earlier = payload() | {'amount': '5', 'as_of': '2025-01-01T00:00:00Z'}
    assert create(client, accounts[0], earlier, key='earlier').status_code == 201
    assert create(client, accounts[1], earlier, key='other').status_code == 201
    overview = client.get('/api/account-valuations').json()
    assert overview['accounts'][0]['latest']['public_id'] == original['public_id']
    subtotal = overview['subtotals'][0]
    assert Decimal(subtotal['amount']) == Decimal('12350.12345678')
    assert subtotal['oldest_as_of'] != subtotal['newest_as_of']
    response = client.delete(f'/api/accounts/{accounts[0].public_id}')
    assert response.status_code in (200, 204), response.text
    assert create(client, accounts[0], earlier, key='archived').status_code == 409
    assert create(client, accounts[0]).json() == original
    assert len(client.get('/api/account-valuations').json()['accounts']) == 2
    exported = client.get('/api/account-valuations/export').json()
    assert exported['snapshot_count'] == 3
    assert not exported['accounts'][0]['is_active']


def test_timezone_ambiguity_and_required_key(env):
    client, sessions, user, accounts, _ = env
    assert client.post(f'/api/account-valuations/accounts/{accounts[0].public_id}', json=payload()).status_code == 422
    user.timezone = 'America/New_York'
    for value in ('2026-11-01T01:30:00', '2026-03-08T02:30:00'):
        assert create(client, accounts[0], payload() | {'as_of': value}).status_code == 422
    assert create(client, accounts[0], payload() | {'as_of': '2026-03-08T07:30:00Z'}).status_code == 201


def test_sqlite_snapshot_precision_survives_reload(env):
    client, _, _, accounts, _ = env
    value = '999999999999.12345678'
    response = create(client, accounts[0], payload() | {'amount': value})
    assert response.status_code == 201, response.text
    assert client.get('/api/account-valuations').json()['accounts'][0]['latest']['amount'] == value
    assert client.get('/api/account-valuations/export').json()['snapshots'][0]['amount'] == value
