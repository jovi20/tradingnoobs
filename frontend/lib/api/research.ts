import { ApiRequestError, fetchAPI } from './core.ts'

export type ResearchSession = 'morning' | 'preopen' | 'intraday' | 'afterhours'
export type ResearchConfidence = 'high' | 'medium' | 'low'
export type ResearchVerdict = 'pending' | 'hit' | 'partial' | 'mixed' | 'missed' | 'falsified' | 'logged'
export type ResearchVerdictFilter = ResearchVerdict | 'read_only'
export type ResearchFeedStatus = 'READY' | 'STALE' | 'UNCONFIGURED' | 'UNAVAILABLE'

export type ResearchLinkTimingStatus = 'AVAILABLE_BEFORE_TRADE' | 'RETROACTIVE' | 'UNKNOWN_TIMING'
export type ResearchPlanTiming = 'PRE_TRADE' | 'POST_HOC'
export type ResearchExecutionStatus =
    | 'FOLLOWED'
    | 'NO_ACTION_PLANNED'
    | 'DEVIATED'
    | 'ADJUSTED_WITH_REASON'
    | 'MISSED_EXECUTION'
    | 'INSUFFICIENT_EVIDENCE'

export interface ResearchCall {
    claim: string
    confidence: ResearchConfidence
    confidence_label: string
    basis: string
    falsifier: string
    verdict: ResearchVerdict
    verdict_label: string
    reviewed_at: string | null
    review: string
}

export interface ResearchBriefSummary {
    id: string
    date: string
    coverage_date: string | null
    session: ResearchSession
    type: 'morning' | 'preopen'
    revision: number
    label: string
    title: string
    summary: string
    structured: boolean
    published_at: string | null
    archive_path: string
    archive_url: string
    source_path: string
    content_sha256: string
    call: ResearchCall | null
}

export interface ResearchAdjacentBrief {
    id: string
    date: string
    label: string
    title: string
    claim: string | null
}

export interface ResearchFeedCounts {
    total: number
    with_call: number
    structured: number
    pending_review: number
    read_only: number
    verdicts: Record<string, number>
}

export interface ResearchFeedIndexResponse {
    status: ResearchFeedStatus
    source_system: 'FINHUB'
    schema_version: string | null
    source_revision: string | null
    generated_at: string | null
    fetched_at: string | null
    archive_base_url: string
    stale: boolean
    error_message: string | null
    counts: ResearchFeedCounts | null
    latest: ResearchBriefSummary | null
    briefs: ResearchBriefSummary[]
}

export interface ResearchBriefDetailResponse extends ResearchBriefSummary {
    schema_version: string
    source_system: 'FINHUB'
    source_revision: string | null
    generated_at: string
    fetched_at: string
    archive_base_url: string
    stale: boolean
    content_markdown: string
    prev: ResearchAdjacentBrief | null
    next: ResearchAdjacentBrief | null
}

export interface ResearchIndexQuery {
    refresh?: boolean
    session?: ResearchSession
    verdict?: ResearchVerdictFilter
    limit?: number
}

export interface PositionResearchLinkItem {
    public_id: string
    trading_position_public_id: string
    position_event_public_id: string | null
    source_system: 'FINHUB'
    brief_id: string
    brief_date: string
    coverage_date: string | null
    source_revision: string | null
    brief_title: string
    archive_url: string
    published_at: string | null
    excerpt: string
    locator: string | null
    personal_plan: string | null
    timing_status: ResearchLinkTimingStatus
    is_plan_retroactive: boolean
    target_trade_time: string
    linked_at: string
    created_at: string
    updated_at: string
}

export interface PositionResearchLinkCreateInput {
    brief_id: string
    position_event_public_id?: string | null
    excerpt: string
    locator?: string | null
    personal_plan?: string | null
    brief_date?: string | null
    coverage_date?: string | null
    source_revision?: string | null
    brief_title?: string | null
    archive_url?: string | null
    published_at?: string | null
}

export interface PositionResearchLinkUpdateInput {
    excerpt?: string | null
    locator?: string | null
    personal_plan?: string | null
}

export interface ResearchExecutionCheckItem {
    public_id: string
    source_system: 'FINHUB'
    brief_id: string
    brief_date: string
    coverage_date: string | null
    source_revision: string | null
    subject_label: string | null
    excerpt: string
    personal_plan: string | null
    plan_timing: ResearchPlanTiming
    execution_status: ResearchExecutionStatus
    reflection_note: string | null
    next_improvement: string | null
    linked_position_public_ids: string[]
    checked_at: string
    created_at: string
    updated_at: string
}

export interface ResearchExecutionCheckCreateInput {
    brief_id: string
    subject_label?: string | null
    excerpt: string
    personal_plan?: string | null
    plan_timing?: ResearchPlanTiming
    execution_status: ResearchExecutionStatus
    reflection_note?: string | null
    next_improvement?: string | null
    linked_position_public_ids?: string[]
    brief_date?: string | null
    coverage_date?: string | null
    source_revision?: string | null
}

export interface ResearchExecutionCheckUpdateInput {
    subject_label?: string | null
    excerpt?: string | null
    personal_plan?: string | null
    plan_timing?: ResearchPlanTiming | null
    execution_status?: ResearchExecutionStatus | null
    reflection_note?: string | null
    next_improvement?: string | null
    linked_position_public_ids?: string[] | null
}

export interface ResearchExecutionCheckQuery {
    brief_id?: string
    execution_status?: ResearchExecutionStatus
    limit?: number
}

export interface CrossReviewEvidenceRef {
    kind: 'position' | 'research_link' | 'execution_check' | 'research_brief'
    ref_id: string
    label: string
}

export interface CrossReviewPreviewResponse {
    prompt_text: string
    included_fields: string[]
    excluded_fields: string[]
    evidence_refs: CrossReviewEvidenceRef[]
}

export interface LinkablePositionOption {
    truthPositionPublicId: string
    symbol: string
    direction: string
    status: string
    openedAt: string
}

export interface PersonalAIProfileSummary {
    id: string
    label: string
    configured: boolean
    enabled: boolean
    endpoint: string
    model: string
    source: string
    protocol: 'chat' | 'responses' | 'gemini'
    effort: string
}

export interface PersonalAIUsageStats {
    input_tokens?: number | null
    output_tokens?: number | null
    reasoning_tokens?: number | null
    cached_input_tokens?: number | null
    total_tokens?: number | null
}

export interface PersonalAICompareResultItem {
    profile_id: string
    label: string
    model: string
    protocol: 'chat' | 'responses' | 'gemini'
    effort: string
    ok: boolean
    message: string | null
    error: string | null
    duration_ms: number
    usage?: PersonalAIUsageStats | null
}

export interface PersonalAICompareResponse {
    results: PersonalAICompareResultItem[]
}

interface RawPositionOptionRow {
    public_id: string
    truth_position_public_id?: string | null
    symbol: string
    direction: string
    status: string
    opened_at: string
}

function buildQuery(params: ResearchIndexQuery = {}): string {
    const search = new URLSearchParams()
    if (params.refresh) search.set('refresh', 'true')
    if (params.session) search.set('session', params.session)
    if (params.verdict) search.set('verdict', params.verdict)
    if (params.limit !== undefined) search.set('limit', String(params.limit))
    const query = search.toString()
    return query ? `?${query}` : ''
}

function buildChecksQuery(params: ResearchExecutionCheckQuery = {}): string {
    const search = new URLSearchParams()
    if (params.brief_id) search.set('brief_id', params.brief_id)
    if (params.execution_status) search.set('execution_status', params.execution_status)
    if (params.limit !== undefined) search.set('limit', String(params.limit))
    const query = search.toString()
    return query ? `?${query}` : ''
}

export const researchAPI = {
    index: (token: string, params: ResearchIndexQuery = {}) =>
        fetchAPI<ResearchFeedIndexResponse>(`/research/index${buildQuery(params)}`, {}, token),
    brief: (briefId: string, token: string, options: { refresh?: boolean } = {}) =>
        fetchAPI<ResearchBriefDetailResponse>(
            `/research/briefs/${encodeURIComponent(briefId)}${options.refresh ? '?refresh=true' : ''}`,
            {},
            token,
        ),
    listPositionLinks: (positionPublicId: string, token: string) =>
        fetchAPI<PositionResearchLinkItem[]>(
            `/research/positions/${encodeURIComponent(positionPublicId)}/links`,
            {},
            token,
        ),
    createPositionLink: (
        positionPublicId: string,
        payload: PositionResearchLinkCreateInput,
        token: string,
    ) =>
        fetchAPI<PositionResearchLinkItem>(
            `/research/positions/${encodeURIComponent(positionPublicId)}/links`,
            {
                method: 'POST',
                body: JSON.stringify(payload),
            },
            token,
        ),
    updatePositionLink: (
        linkPublicId: string,
        payload: PositionResearchLinkUpdateInput,
        token: string,
    ) =>
        fetchAPI<PositionResearchLinkItem>(
            `/research/links/${encodeURIComponent(linkPublicId)}`,
            {
                method: 'PATCH',
                body: JSON.stringify(payload),
            },
            token,
        ),
    deletePositionLink: (linkPublicId: string, token: string) =>
        fetchAPI<null>(
            `/research/links/${encodeURIComponent(linkPublicId)}`,
            { method: 'DELETE' },
            token,
        ),
    listChecks: (token: string, params: ResearchExecutionCheckQuery = {}) =>
        fetchAPI<ResearchExecutionCheckItem[]>(
            `/research/checks${buildChecksQuery(params)}`,
            {},
            token,
        ),
    createCheck: (payload: ResearchExecutionCheckCreateInput, token: string) =>
        fetchAPI<ResearchExecutionCheckItem>(
            '/research/checks',
            {
                method: 'POST',
                body: JSON.stringify(payload),
            },
            token,
        ),
    updateCheck: (
        checkPublicId: string,
        payload: ResearchExecutionCheckUpdateInput,
        token: string,
    ) =>
        fetchAPI<ResearchExecutionCheckItem>(
            `/research/checks/${encodeURIComponent(checkPublicId)}`,
            {
                method: 'PATCH',
                body: JSON.stringify(payload),
            },
            token,
        ),
    deleteCheck: (checkPublicId: string, token: string) =>
        fetchAPI<null>(
            `/research/checks/${encodeURIComponent(checkPublicId)}`,
            { method: 'DELETE' },
            token,
        ),
    previewCrossReview: (
        payload: { position_public_id?: string | null; check_public_id?: string | null },
        token: string,
    ) =>
        fetchAPI<CrossReviewPreviewResponse>(
            '/research/cross-review/preview',
            {
                method: 'POST',
                body: JSON.stringify(payload),
            },
            token,
        ),
    listLinkablePositions: async (token: string): Promise<LinkablePositionOption[]> => {
        try {
            const rows = await fetchAPI<RawPositionOptionRow[]>('/positions?limit=40', {}, token)
            if (!Array.isArray(rows)) return []
            const seen = new Set<string>()
            const result: LinkablePositionOption[] = []
            for (const row of rows) {
                const truthId = row.truth_position_public_id?.trim()
                if (!truthId || seen.has(truthId)) continue
                seen.add(truthId)
                result.push({
                    truthPositionPublicId: truthId,
                    symbol: row.symbol,
                    direction: row.direction,
                    status: row.status,
                    openedAt: row.opened_at,
                })
            }
            return result
        } catch {
            return []
        }
    },
    listPersonalAIProfiles: async (token: string): Promise<PersonalAIProfileSummary[] | null> => {
        try {
            const rows = await fetchAPI<PersonalAIProfileSummary[]>('/personal/ai/profiles', {}, token)
            return Array.isArray(rows) ? rows : []
        } catch (err) {
            if (err instanceof ApiRequestError && (err.status === 404 || err.status === 403)) {
                return null
            }
            return null
        }
    },
    runPersonalAICompare: (
        payload: { profile_ids: string[]; text: string },
        token: string,
    ) =>
        fetchAPI<PersonalAICompareResponse>(
            '/personal/ai/compare',
            {
                method: 'POST',
                body: JSON.stringify(payload),
            },
            token,
        ),
    runPersonalAISingle: (
        profileId: string,
        text: string,
        token: string,
    ) =>
        fetchAPI<{ message: string; duration_ms?: number; usage?: PersonalAIUsageStats | null }>(
            `/personal/ai/profiles/${encodeURIComponent(profileId)}/ask`,
            {
                method: 'POST',
                body: JSON.stringify({ text }),
            },
            token,
        ),
}
