"""Finhub read-only research proxy plus owner-scoped links, execution checks, and cross-review preview."""
from __future__ import annotations

from typing import Literal, Optional

from fastapi import APIRouter, Depends, HTTPException, Query, status
from sqlalchemy.orm import Session

from database import get_db
from models import User
from research_schemas import (
    CrossReviewPreviewRequest,
    CrossReviewPreviewResponse,
    PositionResearchLinkCreate,
    PositionResearchLinkResponse,
    PositionResearchLinkUpdate,
    ResearchBriefDetailResponse,
    ResearchExecutionCheckCreate,
    ResearchExecutionCheckResponse,
    ResearchExecutionCheckUpdate,
    ResearchFeedIndexResponse,
    ResearchSession,
)
from services.auth_service import get_current_user
from services.finhub_feed_service import (
    ResearchBriefNotFoundError,
    ResearchSourceUnavailableError,
    get_research_brief_detail,
    get_research_index,
)
from services.research_review_service import (
    build_cross_review_preview,
    create_execution_check,
    create_position_research_link,
    delete_execution_check,
    delete_position_research_link,
    list_execution_checks,
    list_position_research_links,
    update_execution_check,
    update_position_research_link,
)

router = APIRouter(prefix="/api/research", tags=["Research"])


@router.get("/index", response_model=ResearchFeedIndexResponse)
def read_research_index(
    refresh: bool = Query(default=False),
    session: Optional[ResearchSession] = Query(default=None),
    verdict: Optional[Literal["pending", "hit", "partial", "mixed", "missed", "falsified", "logged", "read_only"]] = Query(default=None),
    limit: Optional[int] = Query(default=None, ge=1, le=200),
    current_user: User = Depends(get_current_user),
):
    del current_user
    return get_research_index(
        refresh=refresh,
        session=session,
        verdict=verdict,
        limit=limit,
    )


@router.get("/briefs/{brief_id}", response_model=ResearchBriefDetailResponse)
def read_research_brief(
    brief_id: str,
    refresh: bool = Query(default=False),
    current_user: User = Depends(get_current_user),
):
    del current_user
    try:
        return get_research_brief_detail(brief_id, refresh=refresh)
    except ResearchBriefNotFoundError as exc:
        raise HTTPException(
            status_code=404,
            detail={"code": "RESEARCH_BRIEF_NOT_FOUND", "message": str(exc)},
        ) from exc
    except ResearchSourceUnavailableError as exc:
        raise HTTPException(
            status_code=503,
            detail={
                "code": "RESEARCH_SOURCE_UNAVAILABLE",
                "message": str(exc),
                "archive_base_url": exc.archive_base_url,
            },
        ) from exc


@router.get(
    "/positions/{position_public_id}/links",
    response_model=list[PositionResearchLinkResponse],
)
def get_position_links(
    position_public_id: str,
    current_user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
):
    return list_position_research_links(
        db,
        user_id=current_user.id,
        position_public_id=position_public_id,
    )


@router.post(
    "/positions/{position_public_id}/links",
    response_model=PositionResearchLinkResponse,
    status_code=status.HTTP_201_CREATED,
)
def add_position_link(
    position_public_id: str,
    payload: PositionResearchLinkCreate,
    current_user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
):
    return create_position_research_link(
        db,
        user_id=current_user.id,
        position_public_id=position_public_id,
        payload=payload,
    )


@router.patch(
    "/links/{link_public_id}",
    response_model=PositionResearchLinkResponse,
)
def edit_position_link(
    link_public_id: str,
    payload: PositionResearchLinkUpdate,
    current_user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
):
    return update_position_research_link(
        db,
        user_id=current_user.id,
        link_public_id=link_public_id,
        payload=payload,
    )


@router.delete("/links/{link_public_id}", status_code=status.HTTP_204_NO_CONTENT)
def remove_position_link(
    link_public_id: str,
    current_user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
):
    delete_position_research_link(
        db,
        user_id=current_user.id,
        link_public_id=link_public_id,
    )


@router.get("/checks", response_model=list[ResearchExecutionCheckResponse])
def get_checks(
    brief_id: Optional[str] = Query(default=None),
    limit: int = Query(default=50, ge=1, le=200),
    current_user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
):
    return list_execution_checks(
        db,
        user_id=current_user.id,
        brief_id=brief_id,
        limit=limit,
    )


@router.post(
    "/checks",
    response_model=ResearchExecutionCheckResponse,
    status_code=status.HTTP_201_CREATED,
)
def add_check(
    payload: ResearchExecutionCheckCreate,
    current_user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
):
    return create_execution_check(
        db,
        user_id=current_user.id,
        payload=payload,
    )


@router.patch(
    "/checks/{check_public_id}",
    response_model=ResearchExecutionCheckResponse,
)
def edit_check(
    check_public_id: str,
    payload: ResearchExecutionCheckUpdate,
    current_user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
):
    return update_execution_check(
        db,
        user_id=current_user.id,
        check_public_id=check_public_id,
        payload=payload,
    )


@router.delete("/checks/{check_public_id}", status_code=status.HTTP_204_NO_CONTENT)
def remove_check(
    check_public_id: str,
    current_user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
):
    delete_execution_check(
        db,
        user_id=current_user.id,
        check_public_id=check_public_id,
    )


@router.post(
    "/cross-review/preview",
    response_model=CrossReviewPreviewResponse,
)
def preview_cross_review(
    payload: CrossReviewPreviewRequest,
    current_user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
):
    return build_cross_review_preview(
        db,
        user_id=current_user.id,
        position_public_id=payload.position_public_id,
        check_public_id=payload.check_public_id,
    )
