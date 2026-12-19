"""Observation-only contract, independent of the frozen trading currency contract."""
from datetime import datetime
from decimal import Decimal
from typing import Literal
from pydantic import BaseModel, ConfigDict, Field

ValuationCurrency = Literal['USD', 'HKD', 'USDT']


class ValuationCreate(BaseModel):
    model_config = ConfigDict(extra='forbid', str_strip_whitespace=True)
    amount: Decimal = Field(max_digits=20, decimal_places=8, allow_inf_nan=False)
    currency: ValuationCurrency
    as_of: datetime
    note: str = Field(default='', max_length=1000)


class ValuationRevision(ValuationCreate):
    reason: str = Field(min_length=1, max_length=500)


class ValuationResponse(BaseModel):
    public_id: str
    account_public_id: str
    amount: Decimal
    currency: ValuationCurrency
    as_of: datetime
    source: Literal['MANUAL']
    note: str
    revision_of: str | None
    revision_reason: str
    superseded_by: str | None
    recorded_at: datetime


class ValuationAccount(BaseModel):
    public_id: str
    name: str
    broker: str
    latest: ValuationResponse | None
    stale: bool


class ValuationSubtotal(BaseModel):
    currency: ValuationCurrency
    amount: Decimal
    account_count: int
    oldest_as_of: datetime
    newest_as_of: datetime


class ValuationOverview(BaseModel):
    generated_at: datetime
    stale_after_days: int
    accounts: list[ValuationAccount]
    subtotals: list[ValuationSubtotal]
    missing_account_count: int
    stale_account_count: int


class ValuationExport(BaseModel):
    format: Literal['account-valuations.v1']
    exported_at: datetime
    accounts: list[dict]
    snapshots: list[ValuationResponse]
    snapshot_count: int
    sha256: str
