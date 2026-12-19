import type {
    PersonalAIUsageStats,
    ResearchBriefSummary,
    ResearchCall,
    ResearchExecutionStatus,
    ResearchFeedIndexResponse,
    ResearchLinkTimingStatus,
    ResearchPlanTiming,
    ResearchVerdict,
} from '../api/research.ts'
import type { WorkbenchTone } from './timeline-workbench.ts'

export function verdictToTone(verdict: ResearchVerdict): WorkbenchTone {
    switch (verdict) {
        case 'hit':
            return 'positive'
        case 'partial':
        case 'mixed':
            return 'warning'
        case 'missed':
        case 'falsified':
            return 'negative'
        case 'pending':
        case 'logged':
        default:
            return 'neutral'
    }
}

export const TIMING_STATUS_META: Record<
    ResearchLinkTimingStatus,
    { label: string; description: string; tone: WorkbenchTone }
> = {
    AVAILABLE_BEFORE_TRADE: {
        label: '事前可用',
        description: '研究发布时间早于成交时间，且关联记录于成交之前。',
        tone: 'positive',
    },
    RETROACTIVE: {
        label: '事后补记',
        description: '该关联或计划在成交之后补录，复盘时不会冒充事前依据。',
        tone: 'warning',
    },
    UNKNOWN_TIMING: {
        label: '时序未知',
        description: '研究报告仅含日期、缺少精确发布时间，无法证明事前可读。',
        tone: 'neutral',
    },
}

export const PLAN_TIMING_OPTIONS: Array<{ value: ResearchPlanTiming; label: string; hint: string }> = [
    { value: 'PRE_TRADE', label: '事前计划', hint: '开盘或操作前已明确的纪律' },
    { value: 'POST_HOC', label: '事后补记', hint: '盘后复盘时回溯补充的计划说明' },
]

export const EXECUTION_STATUS_OPTIONS: Array<{
    value: ResearchExecutionStatus
    label: string
    tone: WorkbenchTone
    description: string
}> = [
    {
        value: 'FOLLOWED',
        label: '按计划执行',
        tone: 'positive',
        description: '成交动作与事前研究计划、触发条件一致。',
    },
    {
        value: 'NO_ACTION_PLANNED',
        label: '按纪律观望（零成交）',
        tone: 'positive',
        description: '计划要求不追高或等待条件，实际管住手未成交。',
    },
    {
        value: 'ADJUSTED_WITH_REASON',
        label: '有理由调整',
        tone: 'warning',
        description: '盘中信息变化导致计划微调，并在当时留有明确依据。',
    },
    {
        value: 'DEVIATED',
        label: '执行偏离',
        tone: 'negative',
        description: '实际操作违背了事前纪律（例如超线追高、破位未止损）。',
    },
    {
        value: 'MISSED_EXECUTION',
        label: '未执行',
        tone: 'warning',
        description: '触发条件已出现但犹豫错过，未完成原定操作。',
    },
    {
        value: 'INSUFFICIENT_EVIDENCE',
        label: '证据不足',
        tone: 'neutral',
        description: '缺少事前计划或上下文，暂无法客观判定执行质量。',
    },
]

export function getTimingStatusMeta(status: ResearchLinkTimingStatus) {
    return TIMING_STATUS_META[status] ?? TIMING_STATUS_META.UNKNOWN_TIMING
}

export function getExecutionStatusMeta(status: ResearchExecutionStatus) {
    return EXECUTION_STATUS_OPTIONS.find((item) => item.value === status) ?? EXECUTION_STATUS_OPTIONS[5]
}

export function formatPlanTimingLabel(timing: ResearchPlanTiming): string {
    return timing === 'PRE_TRADE' ? '事前计划' : '事后补记'
}

export function formatUsageSummary(usage?: PersonalAIUsageStats | null): string | null {
    if (!usage) return null
    const parts: string[] = []
    if (typeof usage.input_tokens === 'number') parts.push(`输入 ${usage.input_tokens}`)
    if (typeof usage.output_tokens === 'number') parts.push(`输出 ${usage.output_tokens}`)
    if (typeof usage.reasoning_tokens === 'number' && usage.reasoning_tokens > 0) {
        parts.push(`思考 ${usage.reasoning_tokens}`)
    }
    if (typeof usage.total_tokens === 'number') parts.push(`合计 ${usage.total_tokens} tok`)
    return parts.length > 0 ? parts.join(' · ') : null
}

export function formatCoverageLabel(coverageDate: string | null): string {
    if (!coverageDate) return '美东覆盖日未知'
    const parsed = new Date(`${coverageDate}T12:00:00Z`)
    if (Number.isNaN(parsed.getTime())) return `覆盖美东 ${coverageDate}`
    const weekday = '日一二三四五六'[parsed.getUTCDay()]
    return `覆盖美东 ${coverageDate} 周${weekday}`
}

export function formatPublishedMeta(publishedAt: string | null): string {
    if (!publishedAt) return '发布时间未知（仅日期）'
    const parsed = new Date(publishedAt)
    if (Number.isNaN(parsed.getTime())) return publishedAt
    return parsed.toLocaleString('zh-CN', { hour12: false })
}

export function formatSyncTimestamp(iso: string | null): string | null {
    if (!iso) return null
    const parsed = new Date(iso)
    if (Number.isNaN(parsed.getTime())) return null
    return parsed.toLocaleString('zh-CN', {
        month: '2-digit',
        day: '2-digit',
        hour: '2-digit',
        minute: '2-digit',
        hour12: false,
    })
}

export function hasMeaningfulReview(call: ResearchCall | null): boolean {
    if (!call) return false
    const text = call.review.trim()
    if (!text) return false
    if (call.verdict === 'pending' && text.includes('次日填')) return false
    return true
}

export function formatRevisionBadge(revision: number): string | null {
    return revision > 1 ? `第 ${revision} 版` : null
}

export interface ResearchSummaryCountsView {
    total: number
    withCall: number
    pendingReview: number
    readOnly: number
}

export interface ResearchIndexViewModel {
    status: ResearchFeedIndexResponse['status']
    stale: boolean
    archiveBaseUrl: string
    errorMessage: string | null
    syncedLabel: string | null
    sourceRevisionShort: string | null
    counts: ResearchSummaryCountsView | null
    latest: ResearchBriefSummary | null
    briefs: ResearchBriefSummary[]
}

export function buildResearchIndexViewModel(
    payload: ResearchFeedIndexResponse,
): ResearchIndexViewModel {
    return {
        status: payload.status,
        stale: payload.stale,
        archiveBaseUrl: payload.archive_base_url,
        errorMessage: payload.error_message,
        syncedLabel: formatSyncTimestamp(payload.fetched_at),
        sourceRevisionShort: payload.source_revision ? payload.source_revision.slice(0, 7) : null,
        counts: payload.counts
            ? {
                total: payload.counts.total,
                withCall: payload.counts.with_call,
                pendingReview: payload.counts.pending_review,
                readOnly: payload.counts.read_only,
            }
            : null,
        latest: payload.latest,
        briefs: payload.briefs,
    }
}
