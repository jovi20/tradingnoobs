"""Read-only API router for PJ-006 decision price evidence.

Mounted lazily under ``RuntimeCapability.DECISION_PRICE_EVIDENCE``. Never
performs network calls, never triggers backfill, and strictly enforces owner
boundaries (404 DECISION_NOT_FOUND for missing or foreign impulses).
"""
from __future__ import annotations

from datetime import datetime, timezone

from fastapi import APIRouter, Depends, HTTPException, status
from sqlalchemy.orm import Session

from database import get_db
from decision_price_schemas import ImpulsePriceEvidenceOut, PriceEvidenceWatermarkOut
from decision_schemas import PriceEvaluationOut
from models import (
    DecisionImpulse,
    DecisionImpulseVersion,
    DecisionPriceEvaluation,
    MarketDataWatermark,
    User,
)
from services.auth_service import get_current_user
from services.decision_price.jobs import (
    DPE_PROVIDERS,
    WATERMARK_DATA_TYPE,
    find_price_reference_asset,
)


router = APIRouter(
    prefix="/api/decision-price-evidence",
    tags=["Decision Price Evidence"],
)


def _as_utc(value: datetime) -> datetime:
    if value.tzinfo is None:
        return value.replace(tzinfo=timezone.utc)
    return value.astimezone(timezone.utc)


def _serialize_evaluation(
    row: DecisionPriceEvaluation,
    *,
    impulse_public_id: str,
) -> PriceEvaluationOut:
    return PriceEvaluationOut(
        public_id=row.public_id,
        impulse_public_id=impulse_public_id,
        kind=row.kind,
        result=row.result,
        reason_code=row.reason_code,
        algorithm=row.algorithm,
        impulse_version_no=row.impulse_version_no,
        evaluation_snapshot=row.evaluation_snapshot or {},
        evaluated_at=_as_utc(row.created_at),
    )


def _summarize_watermarks(
    rows: list[MarketDataWatermark],
) -> PriceEvidenceWatermarkOut | None:
    if not rows:
        return None

    covered_froms = [row.covered_from for row in rows if row.covered_from is not None]
    covered_tos = [row.covered_to for row in rows if row.covered_to is not None]
    merged_from = min(covered_froms) if covered_froms else None
    merged_to = max(covered_tos) if covered_tos else None

    success_rows = [row for row in rows if row.last_success_at is not None]
    latest_success = (
        max(success_rows, key=lambda row: (_as_utc(row.last_success_at), row.id))
        if success_rows
        else None
    )

    healthy_success = [row for row in success_rows if not row.last_error]
    error_rows = [row for row in rows if row.last_error]
    yahoo_split_error = next(
        (row for row in error_rows if row.provider == "dpe_yahoo"),
        None,
    )
    if healthy_success:
        best = max(
            healthy_success,
            key=lambda row: (_as_utc(row.last_success_at), row.id),
        )
        # If Finnhub bars succeeded but Yahoo split fetch failed, surface the
        # split error while preserving Finnhub's latest success timestamp.
        if best.provider == "dpe_finnhub" and yahoo_split_error is not None:
            return PriceEvidenceWatermarkOut(
                provider=best.provider,
                last_success_at=_as_utc(best.last_success_at),
                last_error=yahoo_split_error.last_error,
                covered_from=merged_from,
                covered_to=merged_to,
            )
        return PriceEvidenceWatermarkOut(
            provider=best.provider,
            last_success_at=_as_utc(best.last_success_at),
            last_error=None,
            covered_from=merged_from,
            covered_to=merged_to,
        )

    chosen_error = (
        max(
            error_rows,
            key=lambda row: (_as_utc(row.updated_at or row.created_at), row.id),
        )
        if error_rows
        else None
    )
    fallback_row = chosen_error or latest_success or rows[-1]
    return PriceEvidenceWatermarkOut(
        provider=fallback_row.provider,
        last_success_at=(
            _as_utc(latest_success.last_success_at)
            if latest_success is not None and latest_success.last_success_at is not None
            else None
        ),
        last_error=chosen_error.last_error if chosen_error is not None else None,
        covered_from=merged_from,
        covered_to=merged_to,
    )


@router.get(
    "/impulses/{impulse_public_id}",
    response_model=ImpulsePriceEvidenceOut,
)
async def get_impulse_price_evidence(
    impulse_public_id: str,
    current_user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
):
    impulse = (
        db.query(DecisionImpulse)
        .filter(
            DecisionImpulse.user_id == current_user.id,
            DecisionImpulse.public_id == impulse_public_id,
        )
        .first()
    )
    if impulse is None:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail={
                "code": "DECISION_NOT_FOUND",
                "message": "Decision impulse not found.",
            },
        )

    eval_rows = (
        db.query(DecisionPriceEvaluation)
        .filter(
            DecisionPriceEvaluation.user_id == current_user.id,
            DecisionPriceEvaluation.impulse_id == impulse.id,
        )
        .order_by(DecisionPriceEvaluation.id.desc())
        .all()
    )

    latest: dict[str, PriceEvaluationOut] = {}
    history: dict[str, list[PriceEvaluationOut]] = {}
    for row in eval_rows:
        serialized = _serialize_evaluation(row, impulse_public_id=impulse.public_id)
        if row.kind not in latest:
            latest[row.kind] = serialized
        history.setdefault(row.kind, []).append(serialized)

    current_version = (
        db.query(DecisionImpulseVersion)
        .filter(
            DecisionImpulseVersion.user_id == current_user.id,
            DecisionImpulseVersion.impulse_id == impulse.id,
        )
        .order_by(DecisionImpulseVersion.version_no.desc())
        .first()
    )

    watermark: PriceEvidenceWatermarkOut | None = None
    if current_version is not None:
        asset = find_price_reference_asset(
            db,
            market=current_version.market,
            symbol=current_version.symbol,
        )
        if asset is not None:
            wm_rows = (
                db.query(MarketDataWatermark)
                .filter(
                    MarketDataWatermark.asset_id == asset.id,
                    MarketDataWatermark.data_type == WATERMARK_DATA_TYPE,
                    MarketDataWatermark.provider.in_(DPE_PROVIDERS),
                )
                .order_by(MarketDataWatermark.id.asc())
                .all()
            )
            watermark = _summarize_watermarks(wm_rows)

    return ImpulsePriceEvidenceOut(
        impulse_public_id=impulse.public_id,
        latest=latest,
        history=history,
        watermark=watermark,
        last_success_at=watermark.last_success_at if watermark is not None else None,
        last_error=watermark.last_error if watermark is not None else None,
    )
