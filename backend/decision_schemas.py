"""Pydantic request and response contracts for PJ-006 slice 1 decision journal."""
from __future__ import annotations

from datetime import date, datetime
from decimal import Decimal
from typing import Literal

from pydantic import BaseModel, ConfigDict, Field

from valuation_schemas import ValuationOverview

Market = Literal["US", "HK", "CRYPTO", "OTHER"]
PriceCcy = Literal["USD", "HKD", "USDT"]
EntryMode = Literal["LIVE", "BACKFILL"]
ContrarianAnswer = Literal["WOULD_BUY", "WOULD_NOT_BUY", "UNSURE"]
IntendedAction = Literal["BUY", "ADD", "SELL", "REDUCE", "SHORT", "OTHER"]
TriggerType = Literal[
    "SURGE_CHASE",
    "DIP_BUY",
    "PANIC_STOP",
    "SOCIAL_MEDIA",
    "NEWS",
    "OTHER",
]
ImpulseStatus = Literal[
    "OPEN",
    "ABANDONED",
    "EXECUTED",
    "EXECUTED_PENDING_LINK",
    "ARCHIVED_UNREVIEWED",
    "WITHDRAWN",
]
ImpulseDisplayState = Literal[
    "COOLING",
    "AWAITING_REVIEW",
    "ABANDONED",
    "EXECUTED",
    "EXECUTED_LINK_INACTIVE",
    "EXECUTED_PENDING_LINK",
    "ARCHIVED_UNREVIEWED",
    "WITHDRAWN",
]
ImpulseFilterStatus = Literal[
    "OPEN",
    "COOLING",
    "AWAITING_REVIEW",
    "ABANDONED",
    "EXECUTED",
    "EXECUTED_LINK_INACTIVE",
    "EXECUTED_PENDING_LINK",
    "ARCHIVED_UNREVIEWED",
    "WITHDRAWN",
]
ImpulseChangeKind = Literal[
    "CREATE",
    "REVISE",
    "REVIEW",
    "REVISE_REVIEW",
    "ARCHIVE_UNREVIEWED",
    "WITHDRAW",
]
ReviewOutcome = Literal["ABANDONED", "EXECUTED", "EXECUTED_PENDING_LINK"]
ReviewJudgement = Literal["RIGHT", "WRONG", "UNCLEAR"]
ManualPriceKind = Literal["PRICE_OBSERVATION", "TOUCH_CONFIRMATION"]
TouchResult = Literal["TOUCHED", "NOT_TOUCHED"]
TradeLinkInactiveReason = Literal["REVERSED", "POSITION_VOID", "MISSING"]
WeeklyCheckMode = Literal["FULL", "QUICK_NO_CHANGE"]
WeeklyCheckStatus = Literal["COMPLETED", "WITHDRAWN"]
WeeklyCheckChangeKind = Literal["CREATE", "REVISE", "WITHDRAW", "RESTORE"]
ImprovementAction = Literal["KEEP", "REPLACE", "NONE"]
ImprovementStatus = Literal["ACTIVE", "SUPERSEDED", "WITHDRAWN"]
ImprovementChangeKind = Literal["CREATE", "REVISE", "SUPERSEDE", "WITHDRAW"]


class _StrictRequestModel(BaseModel):
    model_config = ConfigDict(extra="forbid", str_strip_whitespace=True)


# ---------------------------------------------------------------------------
# Command (write) request schemas
# ---------------------------------------------------------------------------


class SeenPrice(_StrictRequestModel):
    price: Decimal = Field(gt=0, max_digits=20, decimal_places=8, allow_inf_nan=False)
    currency: PriceCcy
    source: str = Field(min_length=1, max_length=120)


class Backfill(_StrictRequestModel):
    occurred_at: datetime
    reason: str = Field(min_length=1, max_length=300)


class ImpulseCreate(_StrictRequestModel):
    contrarian_answer: ContrarianAnswer
    symbol: str = Field(min_length=1, max_length=32)
    market: Market
    intended_action: IntendedAction
    trigger_type: TriggerType
    trigger_note: str = Field(default="", max_length=500)
    intent_note: str = Field(default="", max_length=500)
    seen_price: SeenPrice | None = None
    cooldown_hours: int = Field(default=24, ge=1, le=720)
    backfill: Backfill | None = None


class ImpulseRevision(_StrictRequestModel):
    expected_version: int = Field(ge=1)
    reason: str = Field(min_length=1, max_length=300)
    symbol: str | None = Field(default=None, min_length=1, max_length=32)
    market: Market | None = None
    intended_action: IntendedAction | None = None
    trigger_type: TriggerType | None = None
    trigger_note: str | None = Field(default=None, max_length=500)
    intent_note: str | None = Field(default=None, max_length=500)
    seen_price: SeenPrice | None = None
    clear_seen_price: bool = False
    cooldown_until: datetime | None = None


class ImpulseReview(_StrictRequestModel):
    expected_version: int = Field(ge=1)
    outcome: ReviewOutcome
    position_event_public_ids: list[str] = Field(default_factory=list, max_length=10)
    pending_link_note: str = Field(default="", max_length=300)
    judgement: ReviewJudgement | None = None
    review_note: str = Field(default="", max_length=1000)
    reason: str = Field(default="", max_length=300)


class Withdraw(_StrictRequestModel):
    expected_version: int = Field(ge=1)
    reason: str = Field(min_length=1, max_length=300)


class WeeklyCheckRestore(_StrictRequestModel):
    expected_version: int = Field(ge=1)
    reason: str = Field(min_length=1, max_length=300)


class ArchiveOverdue(_StrictRequestModel):
    week_start: date


class ManualPriceCreate(_StrictRequestModel):
    kind: ManualPriceKind
    observed_date: date
    price: Decimal | None = Field(
        default=None,
        gt=0,
        max_digits=20,
        decimal_places=8,
        allow_inf_nan=False,
    )
    currency: PriceCcy
    touch_result: TouchResult | None = None
    source_note: str = Field(min_length=1, max_length=200)


class ManualPriceRevision(ManualPriceCreate):
    reason: str = Field(min_length=1, max_length=300)


class ManualPriceWithdraw(_StrictRequestModel):
    reason: str = Field(min_length=1, max_length=300)


class ImprovementChoice(_StrictRequestModel):
    action: ImprovementAction
    text: str | None = Field(default=None, min_length=1, max_length=300)
    expected_active_public_id: str | None = Field(
        default=None,
        min_length=1,
        max_length=36,
    )


class WeeklyCheckCreate(_StrictRequestModel):
    week_start: date
    mode: WeeklyCheckMode
    went_well: str = Field(default="", max_length=1000)
    recurring_issue: str = Field(default="", max_length=1000)
    improvement: ImprovementChoice


class WeeklyCheckRevision(_StrictRequestModel):
    expected_version: int = Field(ge=1)
    mode: WeeklyCheckMode
    went_well: str = Field(default="", max_length=1000)
    recurring_issue: str = Field(default="", max_length=1000)
    improvement: ImprovementChoice
    reason: str = Field(min_length=1, max_length=300)


class ImprovementRevision(_StrictRequestModel):
    expected_version: int = Field(ge=1)
    text: str = Field(min_length=1, max_length=300)
    reason: str = Field(min_length=1, max_length=300)


# ---------------------------------------------------------------------------
# Shared & response schemas
# ---------------------------------------------------------------------------


class TradeCandidateOut(BaseModel):
    position_event_public_id: str
    trading_position_public_id: str
    account_public_id: str
    account_name: str
    symbol: str
    event_type: str
    event_time: datetime
    quantity: Decimal
    price: Decimal
    currency: str


class TradeRef(BaseModel):
    position_event_public_id: str
    trading_position_public_id: str
    account_public_id: str
    account_name: str
    symbol: str
    event_type: str
    event_time: datetime
    quantity: Decimal
    price: Decimal
    currency: str


class PriceOutcomeSummary(BaseModel):
    days: Literal[7, 30]
    sample_count: int
    up: int
    down: int
    flat: int
    unknown: int
    ratios: dict[str, float] | None
    manual_count: int


class PriceEvaluationOut(BaseModel):
    public_id: str
    impulse_public_id: str | None = None
    kind: str
    result: str
    reason_code: str
    algorithm: str
    impulse_version_no: int
    evaluation_snapshot: dict
    evaluated_at: datetime


class TradeLinkOut(BaseModel):
    position_event_public_id: str
    trading_position_public_id: str
    account_public_id: str
    event_type: str
    event_time: datetime
    active: bool
    inactive_reason: TradeLinkInactiveReason | None = None
    symbol_matches: bool = True


class ImpulseVersionOut(BaseModel):
    public_id: str
    version_no: int
    change_kind: ImpulseChangeKind
    reason: str
    symbol: str
    market: Market
    intended_action: IntendedAction
    trigger_type: TriggerType
    trigger_note: str
    intent_note: str
    seen_price: SeenPrice | None
    cooldown_until: datetime
    status: ImpulseStatus
    judgement: ReviewJudgement | None
    review_note: str
    pending_link_note: str
    links: list[TradeLinkOut]
    recorded_at: datetime


class ManualPriceOut(BaseModel):
    public_id: str
    impulse_public_id: str
    kind: ManualPriceKind
    observed_date: date
    price: Decimal | None
    currency: PriceCcy
    touch_result: TouchResult | None
    evaluation_public_id: str | None
    source_note: str
    revision_of: str | None
    superseded_by: str | None
    reason: str
    withdrawn: bool
    recorded_at: datetime


class ImpulseDetail(BaseModel):
    public_id: str
    entry_mode: EntryMode
    backfill_reason: str
    occurred_at: datetime
    recorded_at: datetime
    contrarian_answer: ContrarianAnswer
    current: ImpulseVersionOut
    versions: list[ImpulseVersionOut]
    display_state: ImpulseDisplayState
    reviewed_before_cooldown_end: bool | None
    is_late_reviewed: bool
    manual_prices: list[ManualPriceOut]


class ImpulseSummary(BaseModel):
    public_id: str
    entry_mode: EntryMode
    backfill_reason: str
    occurred_at: datetime
    recorded_at: datetime
    contrarian_answer: ContrarianAnswer
    version_no: int
    symbol: str
    market: Market
    intended_action: IntendedAction
    trigger_type: TriggerType
    trigger_note: str
    intent_note: str
    seen_price: SeenPrice | None
    cooldown_until: datetime
    status: ImpulseStatus
    display_state: ImpulseDisplayState
    judgement: ReviewJudgement | None
    review_note: str
    pending_link_note: str
    link_count: int
    active_link_count: int
    reviewed_before_cooldown_end: bool | None
    is_late_reviewed: bool


class ArchiveOverdueOut(BaseModel):
    week_start: date
    archived_count: int
    archived_impulse_public_ids: list[str]


class ImprovementVersionOut(BaseModel):
    public_id: str
    version_no: int
    change_kind: ImprovementChangeKind
    status: ImprovementStatus
    text: str
    reason: str
    superseded_by_public_id: str | None
    recorded_at: datetime


class ImprovementOut(BaseModel):
    public_id: str
    origin_weekly_check_public_id: str
    recorded_at: datetime
    current: ImprovementVersionOut
    versions: list[ImprovementVersionOut]


class ImprovementsListOut(BaseModel):
    active: ImprovementOut | None
    history: list[ImprovementOut]


class ReviewCounts(BaseModel):
    abandoned: int
    executed: int
    executed_link_inactive: int
    executed_pending_link: int
    unreviewed: int
    late_reviewed: int
    executed_during_cooldown: int
    reviewed_total: int
    ratios: dict[str, float] | None


class MirrorOut(BaseModel):
    symbol: str
    market: Market
    generated_at: datetime
    past_impulses: list[ImpulseSummary]
    review_counts: ReviewCounts
    related_trades: list[TradeRef]
    related_trades_note: str | None = None
    active_improvement: ImprovementOut | None
    price_outcomes: list[PriceOutcomeSummary] | None
    min_sample_for_ratio: int


class WeekBoundsOut(BaseModel):
    week_start: date
    timezone: str
    starts_at: datetime
    ends_at: datetime


class WeeklyTradeItemOut(BaseModel):
    position_event_public_id: str
    trading_position_public_id: str
    account_public_id: str
    account_name: str
    symbol: str
    event_type: str
    event_time: datetime
    missing_reason: bool


class WeeklyFinhubCheckOut(BaseModel):
    public_id: str
    brief_id: str
    brief_date: str
    subject_label: str
    execution_status: str
    next_improvement: str
    checked_at: datetime


class WeeklyJournalEntryOut(BaseModel):
    id: int
    date: date
    excerpt: str


class WeeklyOpenPositionOut(BaseModel):
    public_id: str
    account_public_id: str
    account_name: str
    symbol: str
    side: str
    opened_at: datetime
    base_currency: str


class WeeklyUnbookedOut(BaseModel):
    pending_link_count: int
    note: str


class WeeklyQuickEligibilityOut(BaseModel):
    eligible: bool
    blocking_reasons: list[str]


class WeeklyImpulsesSummaryOut(BaseModel):
    total: int
    by_state: dict[str, int]


class WeeklyCheckVersionOut(BaseModel):
    public_id: str
    version_no: int
    change_kind: WeeklyCheckChangeKind
    reason: str
    status: WeeklyCheckStatus
    completion_mode: WeeklyCheckMode
    went_well: str
    recurring_issue: str
    improvement_public_id: str | None
    summary_snapshot: dict
    recorded_at: datetime


class WeeklyCheckDetail(BaseModel):
    public_id: str
    week: WeekBoundsOut
    recorded_at: datetime
    current: WeeklyCheckVersionOut
    versions: list[WeeklyCheckVersionOut]


class WeeklyCurrentOut(BaseModel):
    generated_at: datetime
    week: WeekBoundsOut
    check: WeeklyCheckDetail | None
    trades: list[WeeklyTradeItemOut]
    pending_reasons: list[WeeklyTradeItemOut]
    impulses_due: list[ImpulseSummary]
    impulses_overdue: list[ImpulseSummary]
    impulses_this_week: WeeklyImpulsesSummaryOut
    finhub_checks: list[WeeklyFinhubCheckOut]
    finhub_next_improvements: list[str]
    journal_entries_count: int
    journal_entries: list[WeeklyJournalEntryOut]
    open_positions: list[WeeklyOpenPositionOut]
    latest_snapshots: ValuationOverview
    unbooked: WeeklyUnbookedOut
    active_improvement: ImprovementOut | None
    quick_eligible: WeeklyQuickEligibilityOut


class WeeklyHistoryItemOut(BaseModel):
    week: WeekBoundsOut
    check: WeeklyCheckDetail | None
    missing: bool


class DecisionImpulseExportOut(BaseModel):
    public_id: str
    entry_mode: EntryMode
    backfill_reason: str
    occurred_at: datetime
    recorded_at: datetime
    contrarian_answer: ContrarianAnswer
    versions: list[ImpulseVersionOut]


class DecisionExportCounts(BaseModel):
    impulses: int
    impulse_versions: int
    trade_links: int
    manual_prices: int
    price_evaluations: int
    weekly_checks: int
    weekly_check_versions: int
    improvements: int
    improvement_versions: int


class DecisionExport(BaseModel):
    format: Literal["decision-journal.v1"]
    exported_at: datetime
    timezone: str
    impulses: list[DecisionImpulseExportOut]
    manual_prices: list[ManualPriceOut]
    price_evaluations: list[PriceEvaluationOut]
    weekly_checks: list[WeeklyCheckDetail]
    improvements: list[ImprovementOut]
    counts: DecisionExportCounts
    sha256: str
