"""Read-only Finhub research feed response contracts (Phase 1)."""
from __future__ import annotations

from typing import Literal, Optional
from pydantic import BaseModel, ConfigDict, Field, field_validator

ResearchSession = Literal["morning", "preopen", "intraday", "afterhours"]
ResearchConfidence = Literal["high", "medium", "low"]
ResearchVerdict = Literal["pending", "hit", "partial", "mixed", "missed", "falsified", "logged"]
ResearchFeedStatus = Literal["READY", "STALE", "UNCONFIGURED", "UNAVAILABLE"]


class ResearchCall(BaseModel):
    model_config = ConfigDict(extra="ignore")

    claim: str
    confidence: ResearchConfidence
    confidence_label: str
    basis: str = ""
    falsifier: str = ""
    verdict: ResearchVerdict
    verdict_label: str
    reviewed_at: Optional[str] = None
    review: str = ""


class ResearchBriefSummary(BaseModel):
    model_config = ConfigDict(extra="ignore")

    id: str
    date: str
    coverage_date: Optional[str] = None
    session: ResearchSession
    type: Literal["morning", "preopen"]
    revision: int = Field(ge=1)
    label: str
    title: str
    summary: str
    structured: bool
    published_at: Optional[str] = None
    archive_path: str
    archive_url: str
    source_path: str
    content_sha256: str
    call: Optional[ResearchCall] = None


class ResearchAdjacentBrief(BaseModel):
    model_config = ConfigDict(extra="ignore")

    id: str
    date: str
    label: str
    title: str
    claim: Optional[str] = None


class ResearchFeedCounts(BaseModel):
    model_config = ConfigDict(extra="ignore")

    total: int = Field(ge=0)
    with_call: int = Field(ge=0)
    structured: int = Field(ge=0)
    pending_review: int = Field(ge=0)
    read_only: int = Field(ge=0)
    verdicts: dict[str, int] = Field(default_factory=dict)


class ResearchFeedIndexResponse(BaseModel):
    status: ResearchFeedStatus
    source_system: Literal["FINHUB"] = "FINHUB"
    schema_version: Optional[str] = None
    source_revision: Optional[str] = None
    generated_at: Optional[str] = None
    fetched_at: Optional[str] = None
    archive_base_url: str
    stale: bool = False
    error_message: Optional[str] = None
    counts: Optional[ResearchFeedCounts] = None
    latest: Optional[ResearchBriefSummary] = None
    briefs: list[ResearchBriefSummary] = Field(default_factory=list)


class ResearchBriefDetailResponse(ResearchBriefSummary):
    schema_version: str
    source_system: Literal["FINHUB"] = "FINHUB"
    source_revision: Optional[str] = None
    generated_at: str
    fetched_at: str
    archive_base_url: str
    stale: bool = False
    content_markdown: str
    prev: Optional[ResearchAdjacentBrief] = None
    next: Optional[ResearchAdjacentBrief] = None


ResearchLinkTimingStatus = Literal["AVAILABLE_BEFORE_TRADE", "RETROACTIVE", "UNKNOWN_TIMING"]
ExecutionPlanTiming = Literal["PRE_TRADE", "POST_HOC"]
ExecutionStatus = Literal[
    "FOLLOWED",
    "NO_ACTION_PLANNED",
    "DEVIATED",
    "ADJUSTED_WITH_REASON",
    "MISSED_EXECUTION",
    "INSUFFICIENT_EVIDENCE",
]


class PositionResearchLinkCreate(BaseModel):
    model_config = ConfigDict(extra="forbid", str_strip_whitespace=True)

    brief_id: str = Field(min_length=10, max_length=80)
    position_event_public_id: Optional[str] = Field(default=None, max_length=64)
    excerpt: str = Field(min_length=1, max_length=2000)
    locator: str = Field(default="", max_length=160)
    personal_plan: str = Field(default="", max_length=2000)
    brief_date: Optional[str] = Field(default=None, max_length=10)
    coverage_date: Optional[str] = Field(default=None, max_length=10)
    source_revision: Optional[str] = Field(default=None, max_length=64)
    brief_title: Optional[str] = Field(default=None, max_length=300)
    archive_url: Optional[str] = Field(default=None, max_length=500)
    published_at: Optional[str] = Field(default=None, max_length=64)

    @field_validator("locator", "personal_plan", mode="before")
    @classmethod
    def _normalize_optional_text(cls, value):
        return "" if value is None else value


class PositionResearchLinkUpdate(BaseModel):
    model_config = ConfigDict(extra="forbid", str_strip_whitespace=True)

    excerpt: Optional[str] = Field(default=None, min_length=1, max_length=2000)
    locator: Optional[str] = Field(default=None, max_length=160)
    personal_plan: Optional[str] = Field(default=None, max_length=2000)


class PositionResearchLinkResponse(BaseModel):
    public_id: str
    trading_position_public_id: str
    position_event_public_id: Optional[str] = None
    source_system: Literal["FINHUB"] = "FINHUB"
    brief_id: str
    brief_date: str
    coverage_date: Optional[str] = None
    source_revision: Optional[str] = None
    brief_title: str
    archive_url: str
    published_at: Optional[str] = None
    excerpt: str
    locator: str
    personal_plan: str
    timing_status: ResearchLinkTimingStatus
    is_plan_retroactive: bool
    target_trade_time: str
    linked_at: str
    created_at: str
    updated_at: str


class ResearchExecutionCheckCreate(BaseModel):
    model_config = ConfigDict(extra="forbid", str_strip_whitespace=True)

    brief_id: str = Field(min_length=10, max_length=80)
    subject_label: str = Field(default="", max_length=80)
    excerpt: str = Field(min_length=1, max_length=2000)
    personal_plan: str = Field(default="", max_length=2000)
    plan_timing: ExecutionPlanTiming = "POST_HOC"
    execution_status: ExecutionStatus
    reflection_note: str = Field(default="", max_length=3000)
    next_improvement: str = Field(default="", max_length=1000)
    linked_position_public_ids: list[str] = Field(default_factory=list, max_length=20)
    brief_date: Optional[str] = Field(default=None, max_length=10)
    coverage_date: Optional[str] = Field(default=None, max_length=10)
    source_revision: Optional[str] = Field(default=None, max_length=64)

    @field_validator(
        "subject_label",
        "personal_plan",
        "reflection_note",
        "next_improvement",
        mode="before",
    )
    @classmethod
    def _normalize_optional_text(cls, value):
        return "" if value is None else value

    @field_validator("linked_position_public_ids", mode="before")
    @classmethod
    def _normalize_linked_position_ids(cls, value):
        return [] if value is None else value


class ResearchExecutionCheckUpdate(BaseModel):
    model_config = ConfigDict(extra="forbid", str_strip_whitespace=True)

    subject_label: Optional[str] = Field(default=None, max_length=80)
    excerpt: Optional[str] = Field(default=None, min_length=1, max_length=2000)
    personal_plan: Optional[str] = Field(default=None, max_length=2000)
    plan_timing: Optional[ExecutionPlanTiming] = None
    execution_status: Optional[ExecutionStatus] = None
    reflection_note: Optional[str] = Field(default=None, max_length=3000)
    next_improvement: Optional[str] = Field(default=None, max_length=1000)
    linked_position_public_ids: Optional[list[str]] = Field(default=None, max_length=20)


class ResearchExecutionCheckResponse(BaseModel):
    public_id: str
    source_system: Literal["FINHUB"] = "FINHUB"
    brief_id: str
    brief_date: str
    coverage_date: Optional[str] = None
    source_revision: Optional[str] = None
    subject_label: str
    excerpt: str
    personal_plan: str
    plan_timing: ExecutionPlanTiming
    execution_status: ExecutionStatus
    reflection_note: str
    next_improvement: str
    linked_position_public_ids: list[str]
    checked_at: str
    created_at: str
    updated_at: str


class CrossReviewPreviewRequest(BaseModel):
    model_config = ConfigDict(extra="forbid", str_strip_whitespace=True)

    position_public_id: Optional[str] = Field(default=None, max_length=64)
    check_public_id: Optional[str] = Field(default=None, max_length=64)


class CrossReviewEvidenceRef(BaseModel):
    kind: Literal["position", "research_link", "execution_check", "research_brief"]
    ref_id: str
    label: str


class CrossReviewPreviewResponse(BaseModel):
    prompt_text: str
    included_fields: list[str]
    excluded_fields: list[str]
    evidence_refs: list[CrossReviewEvidenceRef]
