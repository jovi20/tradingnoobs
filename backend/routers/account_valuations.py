"""Manual account NAV observations. No ledger writes, FX, market or broker calls."""
from datetime import datetime, timedelta, timezone
from decimal import Decimal
import hashlib
import json
import uuid

from fastapi import APIRouter, Depends, Header, HTTPException, Request
from sqlalchemy import or_
from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import Session, aliased

from database import get_db
from models import AccountValuationSnapshot as Snapshot, TradingAccount, User
from services.auth_service import get_current_user
from services.financial_command_service import (
    FinancialCommandError, begin_financial_command, complete_financial_command,
    financial_request_id, lock_owned_account, permanently_forbid_account_hard_delete,
)
from services.timezone_service import LocalDateTimeError, normalize_user_datetime_to_utc
from valuation_schemas import (
    ValuationAccount, ValuationCreate, ValuationExport, ValuationOverview,
    ValuationResponse, ValuationRevision, ValuationSubtotal,
)

router = APIRouter(prefix='/api/account-valuations', tags=['Account Valuations'])
STALE_DAYS = 7


def utc(value: datetime) -> datetime:
    return value.replace(tzinfo=timezone.utc) if value.tzinfo is None else value.astimezone(timezone.utc)


def fail(code: str, message: str, status: int = 409):
    raise HTTPException(status_code=status, detail={'code': code, 'message': message})


def owned_account(db: Session, user_id: int, public_id: str) -> TradingAccount:
    # Reads must never acquire the SQLite no-op UPDATE lock used by commands.
    row = db.query(TradingAccount).filter_by(user_id=user_id, public_id=public_id).first()
    if row is None:
        fail('ACCOUNT_NOT_FOUND', '账户不存在', 404)
    return row


def owned_rows(db: Session, user_id: int):
    parent = aliased(Snapshot)
    return (db.query(Snapshot)
            .join(TradingAccount, Snapshot.account_id == TradingAccount.id)
            .outerjoin(parent, Snapshot.revision_of_id == parent.id)
            .filter(Snapshot.user_id == user_id, TradingAccount.user_id == user_id,
                    or_(Snapshot.revision_of_id.is_(None),
                        (parent.user_id == user_id) & (parent.account_id == Snapshot.account_id))))


def owned_snapshot(db: Session, user_id: int, public_id: str) -> Snapshot:
    row = owned_rows(db, user_id).filter(Snapshot.public_id == public_id).first()
    if row is None:
        fail('VALUATION_NOT_FOUND', '快照不存在', 404)
    return row


def serialize(row: Snapshot, account: TradingAccount, rows: list[Snapshot]) -> ValuationResponse:
    by_id = {item.id: item for item in rows}
    child = next((item for item in rows if item.revision_of_id == row.id), None)
    parent = by_id.get(row.revision_of_id)
    return ValuationResponse(
        public_id=row.public_id, account_public_id=account.public_id,
        amount=row.amount, currency=row.currency, as_of=utc(row.as_of), source=row.source,
        note=row.note, revision_of=parent.public_id if parent else None,
        revision_reason=row.revision_reason, superseded_by=child.public_id if child else None,
        recorded_at=utc(row.created_at),
    )


@router.get('', response_model=ValuationOverview)
def overview(current_user: User = Depends(get_current_user), db: Session = Depends(get_db)):
    now = datetime.now(timezone.utc)
    accounts = db.query(TradingAccount).filter_by(user_id=current_user.id, is_active=True).order_by(TradingAccount.id).all()
    rows = owned_rows(db, current_user.id).all()
    superseded = {row.revision_of_id for row in rows if row.revision_of_id is not None}
    result = []
    currencies: dict[str, list[Snapshot]] = {}
    for account in accounts:
        candidates = [row for row in rows if row.account_id == account.id and row.id not in superseded]
        latest = max(candidates, key=lambda row: (utc(row.as_of), row.id), default=None)
        stale = latest is not None and utc(latest.as_of) < now - timedelta(days=STALE_DAYS)
        result.append(ValuationAccount(public_id=account.public_id, name=account.name, broker=account.broker,
                                       latest=serialize(latest, account, rows) if latest else None, stale=stale))
        if latest:
            currencies.setdefault(latest.currency, []).append(latest)
    subtotals = [ValuationSubtotal(currency=currency, amount=sum((row.amount for row in group), Decimal('0')),
                                  account_count=len(group), oldest_as_of=min(utc(row.as_of) for row in group),
                                  newest_as_of=max(utc(row.as_of) for row in group))
                 for currency, group in sorted(currencies.items())]
    return ValuationOverview(generated_at=now, stale_after_days=STALE_DAYS, accounts=result, subtotals=subtotals,
                             missing_account_count=sum(item.latest is None for item in result),
                             stale_account_count=sum(item.stale for item in result))


@router.get('/export', response_model=ValuationExport)
def export(current_user: User = Depends(get_current_user), db: Session = Depends(get_db)):
    accounts = db.query(TradingAccount).filter_by(user_id=current_user.id).order_by(TradingAccount.id).all()
    by_id = {account.id: account for account in accounts}
    rows = owned_rows(db, current_user.id).order_by(Snapshot.id).all()
    snapshots = [serialize(row, by_id[row.account_id], rows) for row in rows]
    account_data = [{'public_id': a.public_id, 'name': a.name, 'broker': a.broker, 'is_active': a.is_active} for a in accounts]
    # Hash covers portable account labels plus every observation and revision, not export time.
    payload = {'accounts': account_data, 'snapshots': [row.model_dump(mode='json') for row in snapshots]}
    checksum = hashlib.sha256(json.dumps(payload, sort_keys=True, ensure_ascii=False, separators=(',', ':')).encode()).hexdigest()
    return ValuationExport(format='account-valuations.v1', exported_at=datetime.now(timezone.utc),
                           accounts=account_data, snapshots=snapshots, snapshot_count=len(rows), sha256=checksum)


@router.get('/accounts/{account_public_id}', response_model=list[ValuationResponse])
def history(account_public_id: str, current_user: User = Depends(get_current_user), db: Session = Depends(get_db)):
    account = owned_account(db, current_user.id, account_public_id)
    rows = owned_rows(db, current_user.id).filter(Snapshot.account_id == account.id).order_by(Snapshot.as_of.desc(), Snapshot.id.desc()).all()
    return [serialize(row, account, rows) for row in rows]


def save_snapshot(db: Session, user: User, account_public_id: str, data: ValuationCreate,
                  key: str | None, request_id: str | None, original: Snapshot | None = None):
    account = lock_owned_account(db, user_id=user.id, account_public_id=account_public_id)
    if account is None:
        fail('ACCOUNT_NOT_FOUND', '账户不存在', 404)
    try:
        payload = data.model_dump(mode='json') | {'account_public_id': account.public_id,
                                                 'revision_of': original.public_id if original else None}
        command = begin_financial_command(db, user_id=user.id, scope='account-valuation.append.v1',
                                          idempotency_key=key, request_payload=payload)
        if command.replay_response is not None:
            return command.replay_response
        if not account.is_active:
            fail('VALUATION_ACCOUNT_ARCHIVED', '账户已归档，不能记录新的净资产快照')
        as_of = normalize_user_datetime_to_utc(data.as_of, timezone_name=user.timezone)
        if as_of > datetime.now(timezone.utc):
            fail('VALUATION_FUTURE_TIME', '截至时间不能晚于现在', 422)
        if original and db.query(Snapshot.id).filter_by(revision_of_id=original.id).first():
            fail('VALUATION_ALREADY_REVISED', '这条快照已修订，请刷新后修订最新版本')
        # Serialize all writes for the account. Conflicting observations require an explicit revision.
        rows = owned_rows(db, user.id).filter(Snapshot.account_id == account.id).all()
        superseded = {row.revision_of_id for row in rows}
        if any(row.id not in superseded and row.id != (original.id if original else None) and utc(row.as_of) == as_of for row in rows):
            fail('VALUATION_TIME_CONFLICT', '该时点已有快照，请使用修订')
        row = Snapshot(user_id=user.id, account_id=account.id, amount=data.amount, currency=data.currency,
                       as_of=as_of, source='MANUAL', note=data.note,
                       revision_of_id=original.id if original else None,
                       revision_reason=data.reason if isinstance(data, ValuationRevision) else '',
                       request_id=financial_request_id(request_id, fallback=f'valuation:{uuid.uuid4()}'))
        db.add(row)
        permanently_forbid_account_hard_delete(account)
        db.flush()
        response = serialize(row, account, rows + [row]).model_dump(mode='json')
        complete_financial_command(db, record=command.record, response_json=response, source_fact_public_id=row.public_id)
        db.commit()
        return response
    except (FinancialCommandError, LocalDateTimeError) as exc:
        db.rollback()
        fail(exc.code, str(exc), getattr(exc, 'http_status', 422))
    except IntegrityError:
        db.rollback()
        fail('VALUATION_WRITE_CONFLICT', '记录已变化，请刷新后重试')
    except HTTPException:
        db.rollback()
        raise


@router.post('/accounts/{account_public_id}', response_model=ValuationResponse, status_code=201)
def create(account_public_id: str, data: ValuationCreate, request: Request,
           idempotency_key: str | None = Header(default=None, alias='Idempotency-Key'),
           current_user: User = Depends(get_current_user), db: Session = Depends(get_db)):
    owned_account(db, current_user.id, account_public_id)
    return save_snapshot(db, current_user, account_public_id, data, idempotency_key, getattr(request.state, 'request_id', None))


@router.get('/{snapshot_public_id}', response_model=ValuationResponse)
def detail(snapshot_public_id: str, current_user: User = Depends(get_current_user), db: Session = Depends(get_db)):
    row = owned_snapshot(db, current_user.id, snapshot_public_id)
    account = db.get(TradingAccount, row.account_id)
    rows = owned_rows(db, current_user.id).filter(Snapshot.account_id == row.account_id).all()
    return serialize(row, account, rows)


@router.post('/{snapshot_public_id}/revisions', response_model=ValuationResponse, status_code=201)
def revise(snapshot_public_id: str, data: ValuationRevision, request: Request,
           idempotency_key: str | None = Header(default=None, alias='Idempotency-Key'),
           current_user: User = Depends(get_current_user), db: Session = Depends(get_db)):
    original = owned_snapshot(db, current_user.id, snapshot_public_id)
    account = db.get(TradingAccount, original.account_id)
    return save_snapshot(db, current_user, account.public_id, data, idempotency_key, getattr(request.state, 'request_id', None), original)
