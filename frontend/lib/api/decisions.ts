import type { ValuationOverview } from './account-valuations.ts'
import { fetchAPI } from './core.ts'

export type DecisionMarket = 'US' | 'HK' | 'CRYPTO' | 'OTHER'
export type DecisionPriceCurrency = 'USD' | 'HKD' | 'USDT'
export type EntryMode = 'LIVE' | 'BACKFILL'
export type ContrarianAnswer = 'WOULD_BUY' | 'WOULD_NOT_BUY' | 'UNSURE'
export type IntendedAction = 'BUY' | 'ADD' | 'SELL' | 'REDUCE' | 'SHORT' | 'OTHER'
export type TriggerType =
    | 'SURGE_CHASE'
    | 'DIP_BUY'
    | 'PANIC_STOP'
    | 'SOCIAL_MEDIA'
    | 'NEWS'
    | 'OTHER'
export type ImpulseStatus =
    | 'OPEN'
    | 'ABANDONED'
    | 'EXECUTED'
    | 'EXECUTED_PENDING_LINK'
    | 'ARCHIVED_UNREVIEWED'
    | 'WITHDRAWN'
export type ImpulseDisplayState =
    | 'COOLING'
    | 'AWAITING_REVIEW'
    | 'ABANDONED'
    | 'EXECUTED'
    | 'EXECUTED_LINK_INACTIVE'
    | 'EXECUTED_PENDING_LINK'
    | 'ARCHIVED_UNREVIEWED'
    | 'WITHDRAWN'
export type ImpulseFilterStatus = ImpulseStatus | ImpulseDisplayState
export type ImpulseChangeKind =
    | 'CREATE'
    | 'REVISE'
    | 'REVIEW'
    | 'REVISE_REVIEW'
    | 'ARCHIVE_UNREVIEWED'
    | 'WITHDRAW'
export type ReviewOutcome = 'ABANDONED' | 'EXECUTED' | 'EXECUTED_PENDING_LINK'
export type ReviewJudgement = 'RIGHT' | 'WRONG' | 'UNCLEAR'
export type TradeLinkInactiveReason = 'REVERSED' | 'POSITION_VOID' | 'MISSING'
export type ManualPriceKind = 'PRICE_OBSERVATION' | 'TOUCH_CONFIRMATION'
export type TouchResult = 'TOUCHED' | 'NOT_TOUCHED'
export type PriceEvaluationKind = 'BETTER_PRICE' | 'OUTCOME_7D' | 'OUTCOME_30D'
export type PriceEvaluationResult = 'TOUCHED' | 'NOT_TOUCHED' | 'UP' | 'DOWN' | 'FLAT' | 'UNKNOWN'
export type WeeklyCheckStatus = 'COMPLETED' | 'WITHDRAWN'
export type WeeklyCheckCompletionMode = 'FULL' | 'QUICK_NO_CHANGE'
export type WeeklyCheckChangeKind = 'CREATE' | 'REVISE' | 'WITHDRAW' | 'RESTORE'
export type ImprovementAction = 'KEEP' | 'REPLACE' | 'NONE'
export type ImprovementStatus = 'ACTIVE' | 'SUPERSEDED' | 'WITHDRAWN'
export type ImprovementChangeKind = 'CREATE' | 'REVISE' | 'SUPERSEDE' | 'WITHDRAW'

export interface SeenPrice {
    price: string
    currency: DecisionPriceCurrency
    source: string
}

export interface BackfillInput {
    occurred_at: string
    reason: string
}

export interface ImpulseCreateInput {
    contrarian_answer: ContrarianAnswer
    symbol: string
    market: DecisionMarket
    intended_action: IntendedAction
    trigger_type: TriggerType
    trigger_note?: string
    intent_note?: string
    seen_price?: SeenPrice | null
    cooldown_hours?: number
    backfill?: BackfillInput | null
}

export interface ImpulseRevisionInput {
    expected_version: number
    reason: string
    symbol?: string | null
    market?: DecisionMarket | null
    intended_action?: IntendedAction | null
    trigger_type?: TriggerType | null
    trigger_note?: string | null
    intent_note?: string | null
    seen_price?: SeenPrice | null
    clear_seen_price?: boolean
    cooldown_until?: string | null
}

export interface ImpulseReviewInput {
    expected_version: number
    outcome: ReviewOutcome
    position_event_public_ids?: string[]
    pending_link_note?: string
    judgement?: ReviewJudgement | null
    review_note?: string
    reason?: string
}

export interface DecisionWithdrawInput {
    expected_version: number
    reason: string
}

export interface WeeklyCheckRestoreInput {
    expected_version: number
    reason: string
}

export interface ArchiveOverdueInput {
    week_start: string
}

export interface ManualPriceCreateInput {
    kind: ManualPriceKind
    observed_date: string
    price?: string | null
    currency: DecisionPriceCurrency
    touch_result?: TouchResult | null
    source_note: string
}

export interface ManualPriceRevisionInput extends ManualPriceCreateInput {
    reason: string
}

export interface ManualPriceWithdrawInput {
    reason: string
}

export interface ImprovementChoiceInput {
    action: ImprovementAction
    text?: string | null
    expected_active_public_id?: string | null
}

export interface WeeklyCheckCreateInput {
    week_start: string
    mode: WeeklyCheckCompletionMode
    went_well?: string
    recurring_issue?: string
    improvement: ImprovementChoiceInput
}

export interface WeeklyCheckRevisionInput {
    expected_version: number
    mode: WeeklyCheckCompletionMode
    went_well?: string
    recurring_issue?: string
    improvement: ImprovementChoiceInput
    reason: string
}

export interface ImprovementRevisionInput {
    expected_version: number
    text: string
    reason: string
}

export interface TradeCandidateOut {
    position_event_public_id: string
    trading_position_public_id: string
    account_public_id: string
    account_name: string
    symbol: string
    event_type: string
    event_time: string
    quantity: string
    price: string
    currency: string
}

export interface TradeRef {
    position_event_public_id: string
    trading_position_public_id: string
    account_public_id: string
    account_name: string
    symbol: string
    event_type: string
    event_time: string
    quantity: string
    price: string
    currency: string
}

export interface TradeLinkOut {
    position_event_public_id: string
    trading_position_public_id: string
    account_public_id: string
    event_type: string
    event_time: string
    active: boolean
    inactive_reason: TradeLinkInactiveReason | null
    symbol_matches: boolean
}

export interface ManualPriceOut {
    public_id: string
    impulse_public_id: string
    kind: ManualPriceKind
    observed_date: string
    price: string | null
    currency: DecisionPriceCurrency
    touch_result: TouchResult | null
    evaluation_public_id: string | null
    source_note: string
    revision_of: string | null
    superseded_by: string | null
    reason: string
    withdrawn: boolean
    recorded_at: string
}

export interface ImpulseVersionOut {
    public_id: string
    version_no: number
    change_kind: ImpulseChangeKind
    reason: string
    symbol: string
    market: DecisionMarket
    intended_action: IntendedAction
    trigger_type: TriggerType
    trigger_note: string
    intent_note: string
    seen_price: SeenPrice | null
    cooldown_until: string
    status: ImpulseStatus
    judgement: ReviewJudgement | null
    review_note: string
    pending_link_note: string
    links: TradeLinkOut[]
    recorded_at: string
}

export interface ImpulseDetail {
    public_id: string
    entry_mode: EntryMode
    backfill_reason: string
    occurred_at: string
    recorded_at: string
    contrarian_answer: ContrarianAnswer
    current: ImpulseVersionOut
    versions: ImpulseVersionOut[]
    display_state: ImpulseDisplayState
    reviewed_before_cooldown_end: boolean | null
    is_late_reviewed: boolean
    manual_prices: ManualPriceOut[]
}

export interface ImpulseSummary {
    public_id: string
    entry_mode: EntryMode
    backfill_reason: string
    occurred_at: string
    recorded_at: string
    contrarian_answer: ContrarianAnswer
    version_no: number
    symbol: string
    market: DecisionMarket
    intended_action: IntendedAction
    trigger_type: TriggerType
    trigger_note: string
    intent_note: string
    seen_price: SeenPrice | null
    cooldown_until: string
    status: ImpulseStatus
    display_state: ImpulseDisplayState
    judgement: ReviewJudgement | null
    review_note: string
    pending_link_note: string
    link_count: number
    active_link_count: number
    reviewed_before_cooldown_end: boolean | null
    is_late_reviewed: boolean
}

export interface ArchiveOverdueOut {
    week_start: string
    archived_count: number
    archived_impulse_public_ids: string[]
}

export interface PriceOutcomeSummary {
    days: 7 | 30
    sample_count: number
    up: number
    down: number
    flat: number
    unknown: number
    ratios: Record<string, number> | null
    manual_count: number
}

export interface PriceEvaluationSnapshotBar {
    provider: string
    trading_date: string
    high: string
    low: string
    close: string
    currency: string
    adjustment_mode: string
    received_at: string
}

export interface PriceEvaluationSnapshot {
    algorithm?: string
    impulse_version_no?: number
    P?: string | null
    u?: string | null
    dir?: string | null
    d0?: string | null
    d1?: string | null
    target_date?: string | null
    reference_price?: string | null
    currency?: string | null
    direction?: string | null
    window_start?: string | null
    window_end?: string | null
    touched_date?: string | null
    touched_provider?: string | null
    missing_days?: number | null
    expected_sessions?: string[]
    used_bars?: PriceEvaluationSnapshotBar[]
    split_events?: Record<string, unknown>[]
    split_status?: string
    result?: PriceEvaluationResult | string
    reason_code?: string
    last_success_at?: string | null
    [key: string]: unknown
}

export interface PriceEvaluationOut {
    public_id: string
    impulse_public_id?: string | null
    kind: PriceEvaluationKind | string
    result: PriceEvaluationResult | string
    reason_code: string
    algorithm: string
    impulse_version_no: number
    evaluation_snapshot: PriceEvaluationSnapshot
    evaluated_at: string
}

export interface PriceEvidenceWatermarkOut {
    provider?: string | null
    last_success_at: string | null
    last_error: string | null
    covered_from?: string | null
    covered_to?: string | null
}

export interface ImpulsePriceEvidenceOut {
    impulse_public_id: string
    latest: Partial<Record<PriceEvaluationKind, PriceEvaluationOut | null>>
    history: Partial<Record<PriceEvaluationKind, PriceEvaluationOut[]>>
    watermark?: PriceEvidenceWatermarkOut | null
    watermarks?: PriceEvidenceWatermarkOut[]
    last_success_at?: string | null
    last_error?: string | null
}

export interface ReviewCounts {
    abandoned: number
    executed: number
    executed_link_inactive: number
    executed_pending_link: number
    unreviewed: number
    late_reviewed: number
    executed_during_cooldown: number
    reviewed_total: number
    ratios: Record<string, number> | null
}

export interface ImprovementVersionOut {
    public_id: string
    version_no: number
    change_kind: ImprovementChangeKind
    status: ImprovementStatus
    text: string
    reason: string
    superseded_by_public_id: string | null
    recorded_at: string
}

export interface ImprovementOut {
    public_id: string
    origin_weekly_check_public_id: string
    recorded_at: string
    current: ImprovementVersionOut
    versions: ImprovementVersionOut[]
}

export interface ImprovementsListOut {
    active: ImprovementOut | null
    history: ImprovementOut[]
}

export interface MirrorOut {
    symbol: string
    market: DecisionMarket
    generated_at: string
    past_impulses: ImpulseSummary[]
    review_counts: ReviewCounts
    related_trades: TradeRef[]
    related_trades_note: string | null
    active_improvement: ImprovementOut | null
    price_outcomes: PriceOutcomeSummary[] | null
    min_sample_for_ratio: number
}

export interface WeekBoundsOut {
    week_start: string
    timezone: string
    starts_at: string
    ends_at: string
}

export interface WeeklyCheckVersionOut {
    public_id: string
    version_no: number
    change_kind: WeeklyCheckChangeKind
    reason: string
    status: WeeklyCheckStatus
    completion_mode: WeeklyCheckCompletionMode
    went_well: string
    recurring_issue: string
    improvement_public_id: string | null
    summary_snapshot: Record<string, unknown>
    recorded_at: string
}

export interface WeeklyCheckDetail {
    public_id: string
    week: WeekBoundsOut
    recorded_at: string
    current: WeeklyCheckVersionOut
    versions: WeeklyCheckVersionOut[]
}

export interface WeeklyTradeItemOut {
    position_event_public_id: string
    trading_position_public_id: string
    account_public_id: string
    account_name: string
    symbol: string
    event_type: string
    event_time: string
    missing_reason: boolean
}

export interface WeeklyImpulsesSummaryOut {
    total: number
    by_state: Record<string, number>
}

export interface WeeklyFinhubCheckOut {
    public_id: string
    brief_id: string
    brief_date: string
    subject_label: string
    execution_status: string
    next_improvement: string
    checked_at: string
}

export interface WeeklyJournalEntryOut {
    id: number
    date: string
    excerpt: string
}

export interface WeeklyOpenPositionOut {
    public_id: string
    account_public_id: string
    account_name: string
    symbol: string
    side: string
    opened_at: string
    base_currency: string
}

export interface WeeklyUnbookedOut {
    pending_link_count: number
    note: string
}

export interface WeeklyQuickEligibilityOut {
    eligible: boolean
    blocking_reasons: string[]
}

export interface WeeklyCurrentOut {
    generated_at: string
    week: WeekBoundsOut
    check: WeeklyCheckDetail | null
    trades: WeeklyTradeItemOut[]
    pending_reasons: WeeklyTradeItemOut[]
    impulses_due: ImpulseSummary[]
    impulses_overdue: ImpulseSummary[]
    impulses_this_week: WeeklyImpulsesSummaryOut
    finhub_checks: WeeklyFinhubCheckOut[]
    finhub_next_improvements: string[]
    journal_entries_count: number
    journal_entries: WeeklyJournalEntryOut[]
    open_positions: WeeklyOpenPositionOut[]
    latest_snapshots: ValuationOverview
    unbooked: WeeklyUnbookedOut
    active_improvement: ImprovementOut | null
    quick_eligible: WeeklyQuickEligibilityOut
}

export interface WeeklyHistoryItemOut {
    week: WeekBoundsOut
    check: WeeklyCheckDetail | null
    missing: boolean
}

export interface DecisionImpulseExportOut {
    public_id: string
    entry_mode: EntryMode
    backfill_reason: string
    occurred_at: string
    recorded_at: string
    contrarian_answer: ContrarianAnswer
    versions: ImpulseVersionOut[]
}

export interface DecisionExportCounts {
    impulses: number
    impulse_versions: number
    trade_links: number
    manual_prices: number
    price_evaluations: number
    weekly_checks: number
    weekly_check_versions: number
    improvements: number
    improvement_versions: number
}

export interface DecisionExportOut {
    format: 'decision-journal.v1'
    exported_at: string
    timezone: string
    impulses: DecisionImpulseExportOut[]
    manual_prices: ManualPriceOut[]
    price_evaluations: PriceEvaluationOut[]
    weekly_checks: WeeklyCheckDetail[]
    improvements: ImprovementOut[]
    counts: DecisionExportCounts
    sha256: string
}

export interface ImpulseListQuery {
    status?: ImpulseFilterStatus | ''
    symbol?: string
    market?: DecisionMarket | ''
    limit?: number
    before?: string
}

export interface TradeCandidatesQuery {
    symbol?: string
    market?: DecisionMarket | ''
    since?: string
    limit?: number
}

function buildImpulseListQuery(params: ImpulseListQuery = {}): string {
    const search = new URLSearchParams()
    if (params.status) search.set('status', params.status)
    if (params.symbol?.trim()) search.set('symbol', params.symbol.trim().toUpperCase())
    if (params.market) search.set('market', params.market)
    if (params.limit !== undefined) search.set('limit', String(params.limit))
    if (params.before) search.set('before', params.before)
    const query = search.toString()
    return query ? `?${query}` : ''
}

function buildTradeCandidatesQuery(params: TradeCandidatesQuery = {}): string {
    const search = new URLSearchParams()
    if (params.symbol?.trim()) search.set('symbol', params.symbol.trim().toUpperCase())
    if (params.market) search.set('market', params.market)
    if (params.since) search.set('since', params.since)
    if (params.limit !== undefined) search.set('limit', String(params.limit))
    const query = search.toString()
    return query ? `?${query}` : ''
}

function buildMirrorQuery(params: { symbol: string; market: DecisionMarket }): string {
    const search = new URLSearchParams()
    search.set('symbol', params.symbol.trim().toUpperCase())
    search.set('market', params.market)
    return `?${search.toString()}`
}

export const decisionsAPI = {
    createImpulse: (payload: ImpulseCreateInput, idempotencyKey: string, token: string) =>
        fetchAPI<ImpulseDetail>(
            '/decisions/impulses',
            {
                method: 'POST',
                headers: { 'Idempotency-Key': idempotencyKey },
                body: JSON.stringify(payload),
            },
            token,
        ),
    listImpulses: (token: string, params: ImpulseListQuery = {}) =>
        fetchAPI<ImpulseSummary[]>(`/decisions/impulses${buildImpulseListQuery(params)}`, {}, token),
    getImpulse: (impulseId: string, token: string) =>
        fetchAPI<ImpulseDetail>(`/decisions/impulses/${encodeURIComponent(impulseId)}`, {}, token),
    reviseImpulse: (
        impulseId: string,
        payload: ImpulseRevisionInput,
        idempotencyKey: string,
        token: string,
    ) =>
        fetchAPI<ImpulseDetail>(
            `/decisions/impulses/${encodeURIComponent(impulseId)}/revisions`,
            {
                method: 'POST',
                headers: { 'Idempotency-Key': idempotencyKey },
                body: JSON.stringify(payload),
            },
            token,
        ),
    reviewImpulse: (
        impulseId: string,
        payload: ImpulseReviewInput,
        idempotencyKey: string,
        token: string,
    ) =>
        fetchAPI<ImpulseDetail>(
            `/decisions/impulses/${encodeURIComponent(impulseId)}/reviews`,
            {
                method: 'POST',
                headers: { 'Idempotency-Key': idempotencyKey },
                body: JSON.stringify(payload),
            },
            token,
        ),
    withdrawImpulse: (
        impulseId: string,
        payload: DecisionWithdrawInput,
        idempotencyKey: string,
        token: string,
    ) =>
        fetchAPI<ImpulseDetail>(
            `/decisions/impulses/${encodeURIComponent(impulseId)}/withdraw`,
            {
                method: 'POST',
                headers: { 'Idempotency-Key': idempotencyKey },
                body: JSON.stringify(payload),
            },
            token,
        ),
    archiveOverdueImpulses: (
        payload: ArchiveOverdueInput,
        idempotencyKey: string,
        token: string,
    ) =>
        fetchAPI<ArchiveOverdueOut>(
            '/decisions/impulses/archive-overdue',
            {
                method: 'POST',
                headers: { 'Idempotency-Key': idempotencyKey },
                body: JSON.stringify(payload),
            },
            token,
        ),
    listTradeCandidates: (token: string, params: TradeCandidatesQuery = {}) =>
        fetchAPI<TradeCandidateOut[]>(
            `/decisions/trade-candidates${buildTradeCandidatesQuery(params)}`,
            {},
            token,
        ),
    createManualPrice: (
        impulseId: string,
        payload: ManualPriceCreateInput,
        idempotencyKey: string,
        token: string,
    ) =>
        fetchAPI<ManualPriceOut>(
            `/decisions/impulses/${encodeURIComponent(impulseId)}/manual-prices`,
            {
                method: 'POST',
                headers: { 'Idempotency-Key': idempotencyKey },
                body: JSON.stringify(payload),
            },
            token,
        ),
    reviseManualPrice: (
        manualPriceId: string,
        payload: ManualPriceRevisionInput,
        idempotencyKey: string,
        token: string,
    ) =>
        fetchAPI<ManualPriceOut>(
            `/decisions/manual-prices/${encodeURIComponent(manualPriceId)}/revisions`,
            {
                method: 'POST',
                headers: { 'Idempotency-Key': idempotencyKey },
                body: JSON.stringify(payload),
            },
            token,
        ),
    withdrawManualPrice: (
        manualPriceId: string,
        payload: ManualPriceWithdrawInput,
        idempotencyKey: string,
        token: string,
    ) =>
        fetchAPI<ManualPriceOut>(
            `/decisions/manual-prices/${encodeURIComponent(manualPriceId)}/withdraw`,
            {
                method: 'POST',
                headers: { 'Idempotency-Key': idempotencyKey },
                body: JSON.stringify(payload),
            },
            token,
        ),
    getMirror: (token: string, params: { symbol: string; market: DecisionMarket }) =>
        fetchAPI<MirrorOut>(`/decisions/mirror${buildMirrorQuery(params)}`, {}, token),
    getWeeklyCurrent: (token: string) =>
        fetchAPI<WeeklyCurrentOut>('/decisions/weekly/current', {}, token),
    listWeekly: (token: string, params: { limit?: number } = {}) => {
        const query = params.limit !== undefined ? `?limit=${encodeURIComponent(String(params.limit))}` : ''
        return fetchAPI<WeeklyHistoryItemOut[]>(`/decisions/weekly${query}`, {}, token)
    },
    getWeekly: (weeklyId: string, token: string) =>
        fetchAPI<WeeklyCheckDetail>(`/decisions/weekly/${encodeURIComponent(weeklyId)}`, {}, token),
    createWeekly: (payload: WeeklyCheckCreateInput, idempotencyKey: string, token: string) =>
        fetchAPI<WeeklyCheckDetail>(
            '/decisions/weekly',
            {
                method: 'POST',
                headers: { 'Idempotency-Key': idempotencyKey },
                body: JSON.stringify(payload),
            },
            token,
        ),
    reviseWeekly: (
        weeklyId: string,
        payload: WeeklyCheckRevisionInput,
        idempotencyKey: string,
        token: string,
    ) =>
        fetchAPI<WeeklyCheckDetail>(
            `/decisions/weekly/${encodeURIComponent(weeklyId)}/revisions`,
            {
                method: 'POST',
                headers: { 'Idempotency-Key': idempotencyKey },
                body: JSON.stringify(payload),
            },
            token,
        ),
    withdrawWeekly: (
        weeklyId: string,
        payload: DecisionWithdrawInput,
        idempotencyKey: string,
        token: string,
    ) =>
        fetchAPI<WeeklyCheckDetail>(
            `/decisions/weekly/${encodeURIComponent(weeklyId)}/withdraw`,
            {
                method: 'POST',
                headers: { 'Idempotency-Key': idempotencyKey },
                body: JSON.stringify(payload),
            },
            token,
        ),
    restoreWeekly: (
        weeklyId: string,
        payload: WeeklyCheckRestoreInput,
        idempotencyKey: string,
        token: string,
    ) =>
        fetchAPI<WeeklyCheckDetail>(
            `/decisions/weekly/${encodeURIComponent(weeklyId)}/restore`,
            {
                method: 'POST',
                headers: { 'Idempotency-Key': idempotencyKey },
                body: JSON.stringify(payload),
            },
            token,
        ),
    listImprovements: (token: string) =>
        fetchAPI<ImprovementsListOut>('/decisions/improvements', {}, token),
    reviseImprovement: (
        improvementId: string,
        payload: ImprovementRevisionInput,
        idempotencyKey: string,
        token: string,
    ) =>
        fetchAPI<ImprovementOut>(
            `/decisions/improvements/${encodeURIComponent(improvementId)}/revisions`,
            {
                method: 'POST',
                headers: { 'Idempotency-Key': idempotencyKey },
                body: JSON.stringify(payload),
            },
            token,
        ),
    withdrawImprovement: (
        improvementId: string,
        payload: DecisionWithdrawInput,
        idempotencyKey: string,
        token: string,
    ) =>
        fetchAPI<ImprovementOut>(
            `/decisions/improvements/${encodeURIComponent(improvementId)}/withdraw`,
            {
                method: 'POST',
                headers: { 'Idempotency-Key': idempotencyKey },
                body: JSON.stringify(payload),
            },
            token,
        ),
    exportDecisions: (token: string) =>
        fetchAPI<DecisionExportOut>('/decisions/export', {}, token),
    getImpulsePriceEvidence: (impulseId: string, token: string) =>
        fetchAPI<ImpulsePriceEvidenceOut>(
            `/decision-price-evidence/impulses/${encodeURIComponent(impulseId)}`,
            {},
            token,
        ),
}
