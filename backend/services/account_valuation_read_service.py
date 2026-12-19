"""Read-only account valuation overview service extracted from routers.account_valuations."""
from __future__ import annotations

from datetime import datetime, timedelta, timezone
from decimal import Decimal

from sqlalchemy import or_
from sqlalchemy.orm import Session, aliased

from models import AccountValuationSnapshot as Snapshot, TradingAccount
from valuation_schemas import (
    ValuationAccount,
    ValuationOverview,
    ValuationResponse,
    ValuationSubtotal,
)

STALE_DAYS = 7


def utc(value: datetime) -> datetime:
    return value.replace(tzinfo=timezone.utc) if value.tzinfo is None else value.astimezone(timezone.utc)


def owned_rows(db: Session, user_id: int):
    parent = aliased(Snapshot)
    return (
        db.query(Snapshot)
        .join(TradingAccount, Snapshot.account_id == TradingAccount.id)
        .outerjoin(parent, Snapshot.revision_of_id == parent.id)
        .filter(
            Snapshot.user_id == user_id,
            TradingAccount.user_id == user_id,
            or_(
                Snapshot.revision_of_id.is_(None),
                (parent.user_id == user_id) & (parent.account_id == Snapshot.account_id),
            ),
        )
    )


def serialize(row: Snapshot, account: TradingAccount, rows: list[Snapshot]) -> ValuationResponse:
    by_id = {item.id: item for item in rows}
    child = next((item for item in rows if item.revision_of_id == row.id), None)
    parent = by_id.get(row.revision_of_id)
    return ValuationResponse(
        public_id=row.public_id,
        account_public_id=account.public_id,
        amount=row.amount,
        currency=row.currency,
        as_of=utc(row.as_of),
        source=row.source,
        note=row.note,
        revision_of=parent.public_id if parent else None,
        revision_reason=row.revision_reason,
        superseded_by=child.public_id if child else None,
        recorded_at=utc(row.created_at),
    )


def get_account_valuation_overview(
    db: Session,
    *,
    user_id: int,
    now: datetime | None = None,
) -> ValuationOverview:
    current_time = utc(now) if now is not None else datetime.now(timezone.utc)
    accounts = (
        db.query(TradingAccount)
        .filter_by(user_id=user_id, is_active=True)
        .order_by(TradingAccount.id)
        .all()
    )
    rows = owned_rows(db, user_id).all()
    superseded = {row.revision_of_id for row in rows if row.revision_of_id is not None}
    result = []
    currencies: dict[str, list[Snapshot]] = {}
    for account in accounts:
        candidates = [row for row in rows if row.account_id == account.id and row.id not in superseded]
        latest = max(candidates, key=lambda row: (utc(row.as_of), row.id), default=None)
        stale = latest is not None and utc(latest.as_of) < current_time - timedelta(days=STALE_DAYS)
        result.append(
            ValuationAccount(
                public_id=account.public_id,
                name=account.name,
                broker=account.broker,
                latest=serialize(latest, account, rows) if latest else None,
                stale=stale,
            )
        )
        if latest:
            currencies.setdefault(latest.currency, []).append(latest)
    subtotals = [
        ValuationSubtotal(
            currency=currency,
            amount=sum((row.amount for row in group), Decimal("0")),
            account_count=len(group),
            oldest_as_of=min(utc(row.as_of) for row in group),
            newest_as_of=max(utc(row.as_of) for row in group),
        )
        for currency, group in sorted(currencies.items())
    ]
    return ValuationOverview(
        generated_at=current_time,
        stale_after_days=STALE_DAYS,
        accounts=result,
        subtotals=subtotals,
        missing_account_count=sum(item.latest is None for item in result),
        stale_account_count=sum(item.stale for item in result),
    )
