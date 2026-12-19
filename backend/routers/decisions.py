"""PJ-006 slice 1 decision journal API routes (/api/decisions)."""
from __future__ import annotations

from datetime import datetime

from fastapi import APIRouter, Depends, Header, HTTPException, Query, Request
from sqlalchemy.orm import Session

from database import get_db
from decision_schemas import (
    ArchiveOverdue,
    ArchiveOverdueOut,
    DecisionExport,
    ImpulseCreate,
    ImpulseDetail,
    ImpulseFilterStatus,
    ImpulseReview,
    ImpulseRevision,
    ImpulseSummary,
    ImprovementOut,
    ImprovementRevision,
    ImprovementsListOut,
    ManualPriceCreate,
    ManualPriceOut,
    ManualPriceRevision,
    ManualPriceWithdraw,
    Market,
    MirrorOut,
    TradeCandidateOut,
    WeeklyCheckCreate,
    WeeklyCheckDetail,
    WeeklyCheckRestore,
    WeeklyCheckRevision,
    WeeklyCurrentOut,
    WeeklyHistoryItemOut,
    Withdraw,
)
from models import User
from services.auth_service import get_current_user
from services.decision_journal_service import (
    archive_overdue_impulses,
    create_impulse,
    create_manual_price,
    create_weekly_check,
    restore_weekly_check,
    review_impulse,
    revise_improvement,
    revise_impulse,
    revise_manual_price,
    revise_weekly_check,
    withdraw_improvement,
    withdraw_impulse,
    withdraw_manual_price,
    withdraw_weekly_check,
)
from services.decision_read_service import (
    get_decision_export,
    get_decision_mirror,
    get_impulse_detail,
    get_weekly_check_detail,
    get_weekly_current,
    list_improvements,
    list_impulses,
    list_trade_candidates,
    list_weekly_history,
)
from services.timezone_service import LocalDateTimeError

router = APIRouter(prefix="/api/decisions", tags=["Decisions"])


def _request_id(request: Request) -> str | None:
    return getattr(request.state, "request_id", None)


def _fail(code: str, message: str, status_code: int) -> None:
    raise HTTPException(status_code=status_code, detail={"code": code, "message": message})


@router.post("/impulses", response_model=ImpulseDetail, status_code=201)
def post_impulse(
    data: ImpulseCreate,
    request: Request,
    idempotency_key: str | None = Header(default=None, alias="Idempotency-Key"),
    current_user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
):
    return create_impulse(
        db,
        user=current_user,
        data=data,
        idempotency_key=idempotency_key,
        request_id=_request_id(request),
    )


@router.get("/impulses", response_model=list[ImpulseSummary])
def get_impulses(
    status: ImpulseFilterStatus | None = Query(default=None),
    symbol: str | None = Query(default=None),
    market: Market | None = Query(default=None),
    limit: int = Query(default=20, ge=1, le=100),
    before: datetime | None = Query(default=None),
    current_user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
):
    try:
        return list_impulses(
            db,
            user=current_user,
            status_filter=status,
            symbol=symbol,
            market=market,
            before=before,
            limit=limit,
        )
    except LocalDateTimeError as exc:
        _fail(exc.code, str(exc), 422)


@router.post("/impulses/archive-overdue", response_model=ArchiveOverdueOut)
def post_archive_overdue(
    data: ArchiveOverdue,
    request: Request,
    idempotency_key: str | None = Header(default=None, alias="Idempotency-Key"),
    current_user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
):
    return archive_overdue_impulses(
        db,
        user=current_user,
        data=data,
        idempotency_key=idempotency_key,
        request_id=_request_id(request),
    )


@router.get("/impulses/{impulse_public_id}", response_model=ImpulseDetail)
def get_impulse(
    impulse_public_id: str,
    current_user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
):
    detail = get_impulse_detail(
        db,
        user_id=current_user.id,
        impulse_public_id=impulse_public_id,
    )
    if detail is None:
        _fail("DECISION_NOT_FOUND", "冲动记录不存在", 404)
    return detail


@router.post(
    "/impulses/{impulse_public_id}/revisions",
    response_model=ImpulseDetail,
    status_code=201,
)
def post_impulse_revision(
    impulse_public_id: str,
    data: ImpulseRevision,
    request: Request,
    idempotency_key: str | None = Header(default=None, alias="Idempotency-Key"),
    current_user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
):
    return revise_impulse(
        db,
        user=current_user,
        impulse_public_id=impulse_public_id,
        data=data,
        idempotency_key=idempotency_key,
        request_id=_request_id(request),
    )


@router.post(
    "/impulses/{impulse_public_id}/reviews",
    response_model=ImpulseDetail,
    status_code=201,
)
def post_impulse_review(
    impulse_public_id: str,
    data: ImpulseReview,
    request: Request,
    idempotency_key: str | None = Header(default=None, alias="Idempotency-Key"),
    current_user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
):
    return review_impulse(
        db,
        user=current_user,
        impulse_public_id=impulse_public_id,
        data=data,
        idempotency_key=idempotency_key,
        request_id=_request_id(request),
    )


@router.post(
    "/impulses/{impulse_public_id}/withdraw",
    response_model=ImpulseDetail,
    status_code=201,
)
def post_impulse_withdraw(
    impulse_public_id: str,
    data: Withdraw,
    request: Request,
    idempotency_key: str | None = Header(default=None, alias="Idempotency-Key"),
    current_user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
):
    return withdraw_impulse(
        db,
        user=current_user,
        impulse_public_id=impulse_public_id,
        data=data,
        idempotency_key=idempotency_key,
        request_id=_request_id(request),
    )


@router.post(
    "/impulses/{impulse_public_id}/manual-prices",
    response_model=ManualPriceOut,
    status_code=201,
)
def post_manual_price(
    impulse_public_id: str,
    data: ManualPriceCreate,
    request: Request,
    idempotency_key: str | None = Header(default=None, alias="Idempotency-Key"),
    current_user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
):
    return create_manual_price(
        db,
        user=current_user,
        impulse_public_id=impulse_public_id,
        data=data,
        idempotency_key=idempotency_key,
        request_id=_request_id(request),
    )


@router.post(
    "/manual-prices/{manual_price_public_id}/revisions",
    response_model=ManualPriceOut,
    status_code=201,
)
def post_manual_price_revision(
    manual_price_public_id: str,
    data: ManualPriceRevision,
    request: Request,
    idempotency_key: str | None = Header(default=None, alias="Idempotency-Key"),
    current_user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
):
    return revise_manual_price(
        db,
        user=current_user,
        manual_price_public_id=manual_price_public_id,
        data=data,
        idempotency_key=idempotency_key,
        request_id=_request_id(request),
    )


@router.post(
    "/manual-prices/{manual_price_public_id}/withdraw",
    response_model=ManualPriceOut,
    status_code=201,
)
def post_manual_price_withdraw(
    manual_price_public_id: str,
    data: ManualPriceWithdraw,
    request: Request,
    idempotency_key: str | None = Header(default=None, alias="Idempotency-Key"),
    current_user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
):
    return withdraw_manual_price(
        db,
        user=current_user,
        manual_price_public_id=manual_price_public_id,
        data=data,
        idempotency_key=idempotency_key,
        request_id=_request_id(request),
    )


@router.get("/trade-candidates", response_model=list[TradeCandidateOut])
def get_trade_candidates(
    symbol: str | None = Query(default=None),
    market: Market | None = Query(default=None),
    since: datetime | None = Query(default=None),
    limit: int = Query(default=20, ge=1, le=50),
    current_user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
):
    try:
        return list_trade_candidates(
            db,
            user=current_user,
            symbol=symbol,
            market=market,
            since=since,
            limit=limit,
        )
    except LocalDateTimeError as exc:
        _fail(exc.code, str(exc), 422)


@router.get("/mirror", response_model=MirrorOut)
def get_mirror(
    symbol: str = Query(..., min_length=1, max_length=32),
    market: Market = Query(...),
    current_user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
):
    if not symbol.strip():
        _fail("DECISION_VALIDATION_FAILED", "标的不能为空", 422)
    return get_decision_mirror(
        db,
        user=current_user,
        symbol=symbol,
        market=market,
    )


@router.get("/weekly/current", response_model=WeeklyCurrentOut)
def get_weekly_current_route(
    current_user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
):
    return get_weekly_current(db, user=current_user)


@router.get("/weekly", response_model=list[WeeklyHistoryItemOut])
def get_weekly_list(
    limit: int = Query(default=12, ge=1, le=52),
    current_user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
):
    return list_weekly_history(db, user=current_user, limit=limit)


@router.post("/weekly", response_model=WeeklyCheckDetail, status_code=201)
def post_weekly_check(
    data: WeeklyCheckCreate,
    request: Request,
    idempotency_key: str | None = Header(default=None, alias="Idempotency-Key"),
    current_user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
):
    return create_weekly_check(
        db,
        user=current_user,
        data=data,
        idempotency_key=idempotency_key,
        request_id=_request_id(request),
    )


@router.get("/weekly/{weekly_check_public_id}", response_model=WeeklyCheckDetail)
def get_weekly_detail(
    weekly_check_public_id: str,
    current_user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
):
    detail = get_weekly_check_detail(
        db,
        user_id=current_user.id,
        weekly_check_public_id=weekly_check_public_id,
    )
    if detail is None:
        _fail("DECISION_NOT_FOUND", "周检记录不存在", 404)
    return detail


@router.post(
    "/weekly/{weekly_check_public_id}/revisions",
    response_model=WeeklyCheckDetail,
    status_code=201,
)
def post_weekly_revision(
    weekly_check_public_id: str,
    data: WeeklyCheckRevision,
    request: Request,
    idempotency_key: str | None = Header(default=None, alias="Idempotency-Key"),
    current_user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
):
    return revise_weekly_check(
        db,
        user=current_user,
        weekly_check_public_id=weekly_check_public_id,
        data=data,
        idempotency_key=idempotency_key,
        request_id=_request_id(request),
    )


@router.post(
    "/weekly/{weekly_check_public_id}/withdraw",
    response_model=WeeklyCheckDetail,
    status_code=201,
)
def post_weekly_withdraw(
    weekly_check_public_id: str,
    data: Withdraw,
    request: Request,
    idempotency_key: str | None = Header(default=None, alias="Idempotency-Key"),
    current_user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
):
    return withdraw_weekly_check(
        db,
        user=current_user,
        weekly_check_public_id=weekly_check_public_id,
        data=data,
        idempotency_key=idempotency_key,
        request_id=_request_id(request),
    )


@router.post(
    "/weekly/{weekly_check_public_id}/restore",
    response_model=WeeklyCheckDetail,
    status_code=201,
)
def post_weekly_restore(
    weekly_check_public_id: str,
    data: WeeklyCheckRestore,
    request: Request,
    idempotency_key: str | None = Header(default=None, alias="Idempotency-Key"),
    current_user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
):
    return restore_weekly_check(
        db,
        user=current_user,
        weekly_check_public_id=weekly_check_public_id,
        data=data,
        idempotency_key=idempotency_key,
        request_id=_request_id(request),
    )


@router.get("/improvements", response_model=ImprovementsListOut)
def get_improvements(
    current_user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
):
    return list_improvements(db, user_id=current_user.id)


@router.post(
    "/improvements/{improvement_public_id}/revisions",
    response_model=ImprovementOut,
    status_code=201,
)
def post_improvement_revision(
    improvement_public_id: str,
    data: ImprovementRevision,
    request: Request,
    idempotency_key: str | None = Header(default=None, alias="Idempotency-Key"),
    current_user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
):
    return revise_improvement(
        db,
        user=current_user,
        improvement_public_id=improvement_public_id,
        data=data,
        idempotency_key=idempotency_key,
        request_id=_request_id(request),
    )


@router.post(
    "/improvements/{improvement_public_id}/withdraw",
    response_model=ImprovementOut,
    status_code=201,
)
def post_improvement_withdraw(
    improvement_public_id: str,
    data: Withdraw,
    request: Request,
    idempotency_key: str | None = Header(default=None, alias="Idempotency-Key"),
    current_user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
):
    return withdraw_improvement(
        db,
        user=current_user,
        improvement_public_id=improvement_public_id,
        data=data,
        idempotency_key=idempotency_key,
        request_id=_request_id(request),
    )


@router.get("/export", response_model=DecisionExport)
def get_export(
    current_user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
):
    return get_decision_export(db, user=current_user)
