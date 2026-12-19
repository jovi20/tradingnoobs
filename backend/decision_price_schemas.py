"""Response wrapper schemas for /api/decision-price-evidence endpoints.

Reuses ``PriceEvaluationOut`` defined by A in ``decision_schemas.py``.
"""
from __future__ import annotations

from datetime import date, datetime

from pydantic import BaseModel

from decision_schemas import PriceEvaluationOut


class PriceEvidenceWatermarkOut(BaseModel):
    provider: str | None = None
    last_success_at: datetime | None = None
    last_error: str | None = None
    covered_from: date | None = None
    covered_to: date | None = None


class ImpulsePriceEvidenceOut(BaseModel):
    impulse_public_id: str
    latest: dict[str, PriceEvaluationOut]
    history: dict[str, list[PriceEvaluationOut]]
    watermark: PriceEvidenceWatermarkOut | None = None
    last_success_at: datetime | None = None
    last_error: str | None = None
