import { ApiRequestError } from '../api/core.ts'
import type {
    ContrarianAnswer,
    DecisionMarket,
    DecisionPriceCurrency,
    ImpulseDisplayState,
    ImpulsePriceEvidenceOut,
    ImpulseSummary,
    IntendedAction,
    ManualPriceOut,
    MirrorOut,
    PriceEvaluationOut,
    PriceOutcomeSummary,
    ReviewCounts,
    ReviewJudgement,
    TradeLinkInactiveReason,
    TriggerType,
    WeeklyCurrentOut,
} from '../api/decisions.ts'
import {
    isEffectiveCapabilityEnabled,
    normalizeEffectiveCapabilities,
    type EffectiveCapabilities,
    type EffectiveCapabilityInput,
} from '../effective-capabilities.ts'
import type { WorkbenchTone } from './timeline-workbench.ts'

export const DECISION_MIN_SAMPLE_FOR_RATIO = 10

export const CONTRARIAN_PROMPT_QUESTION = '如果今天没涨，我还会买吗？'

export const CONTRARIAN_ANSWER_OPTIONS: ReadonlyArray<{
    value: ContrarianAnswer
    label: string
    hint: string
}> = [
    { value: 'WOULD_BUY', label: '会', hint: '不靠今天的价格变动也想做' },
    { value: 'WOULD_NOT_BUY', label: '不会', hint: '先记下来，冷静 24 小时再看' },
    { value: 'UNSURE', label: '说不准', hint: '还不确定，先给决定留出缓冲' },
]

export const MARKET_OPTIONS: ReadonlyArray<{ value: DecisionMarket; label: string }> = [
    { value: 'US', label: '美股' },
    { value: 'HK', label: '港股' },
    { value: 'CRYPTO', label: '加密' },
    { value: 'OTHER', label: '其他' },
]

export const PRICE_CURRENCY_OPTIONS: ReadonlyArray<DecisionPriceCurrency> = ['USD', 'HKD', 'USDT']

export const INTENDED_ACTION_OPTIONS: ReadonlyArray<{ value: IntendedAction; label: string }> = [
    { value: 'BUY', label: '买入' },
    { value: 'ADD', label: '加仓' },
    { value: 'SELL', label: '卖出' },
    { value: 'REDUCE', label: '减仓' },
    { value: 'SHORT', label: '做空' },
    { value: 'OTHER', label: '其他' },
]

export const TRIGGER_TYPE_OPTIONS: ReadonlyArray<{ value: TriggerType; label: string }> = [
    { value: 'SURGE_CHASE', label: '暴涨追入' },
    { value: 'DIP_BUY', label: '暴跌抄底' },
    { value: 'PANIC_STOP', label: '恐慌止损' },
    { value: 'SOCIAL_MEDIA', label: '社交媒体' },
    { value: 'NEWS', label: '新闻' },
    { value: 'OTHER', label: '其他' },
]

export const REVIEW_JUDGEMENT_OPTIONS: ReadonlyArray<{ value: ReviewJudgement; label: string }> = [
    { value: 'RIGHT', label: '事后看对' },
    { value: 'WRONG', label: '事后看错' },
    { value: 'UNCLEAR', label: '说不清' },
]

export const DISPLAY_STATE_META: Readonly<
    Record<ImpulseDisplayState, { label: string; tone: WorkbenchTone }>
> = {
    COOLING: { label: '冷静中', tone: 'warning' },
    AWAITING_REVIEW: { label: '待复核', tone: 'review' },
    // Spec §5.1: “放弃”不标注为成功；保持中性配色
    ABANDONED: { label: '已放弃', tone: 'neutral' },
    EXECUTED: { label: '已执行', tone: 'neutral' },
    EXECUTED_LINK_INACTIVE: { label: '已执行（关联失效）', tone: 'warning' },
    EXECUTED_PENDING_LINK: { label: '已执行 · 待关联', tone: 'warning' },
    ARCHIVED_UNREVIEWED: { label: '已归档（未复核）', tone: 'neutral' },
    WITHDRAWN: { label: '已撤回', tone: 'neutral' },
}

const CHANGE_KIND_LABELS: Readonly<Record<string, string>> = {
    CREATE: '创建',
    REVISE: '修订内容',
    REVIEW: '首次复核',
    REVISE_REVIEW: '复核改判',
    ARCHIVE_UNREVIEWED: '断更归档',
    WITHDRAW: '撤回',
    RESTORE: '恢复',
    SUPERSEDE: '已被替代',
}

const LINK_INACTIVE_REASON_LABELS: Readonly<Record<TradeLinkInactiveReason, string>> = {
    REVERSED: '该笔成交已被撤销（REVERSAL）',
    POSITION_VOID: '所属持仓已作废（VOID）',
    MISSING: '原成交记录已缺失',
}

const PRICE_REASON_CODE_LABELS: Readonly<Record<string, string>> = {
    INCOMPLETE: '窗口内日线不完整或尚未收盘',
    UNIT_MISMATCH: '看到价与日线计价单位不一致，不作 1:1 换算',
    SPLIT_IN_WINDOW: '窗口内发生拆股，名义参考价不可比',
    SPLIT_STATUS_UNKNOWN: '拆股状态未知，暂不判定',
    UNSUPPORTED_MARKET: '该市场第一刀不抓取日线，请使用手动填价',
    NO_REFERENCE: '缺少可比参考价',
}

const TRADE_EVENT_TYPE_LABELS: Readonly<Record<string, string>> = {
    OPEN: '开仓',
    ADD: '加仓',
    REDUCE: '减仓',
    CLOSE: '平仓',
}

const QUICK_BLOCKER_LABELS: Readonly<Record<string, string>> = {
    TRADES_PRESENT: '本周存在有效成交记录',
    IMPULSES_CREATED_THIS_WEEK: '本周新建了冲动记录',
    IMPULSES_AWAITING_REVIEW: '存在尚未复核的到期冲动',
    IMPROVEMENT_REPLACE_NOT_ALLOWED: '一键完成仅支持沿用或不设置改进项',
}

const DECISION_ERROR_MESSAGES: Readonly<Record<string, string>> = {
    DECISION_NOT_FOUND: '未找到该决策记录。',
    DECISION_LINK_TARGET_NOT_FOUND: '找不到要关联的成交记录。',
    DECISION_VERSION_CONFLICT: '记录版本已更新，请刷新后再提交。',
    DECISION_INVALID_TRANSITION: '当前状态不允许执行该操作。',
    DECISION_LINK_TARGET_INACTIVE: '所选成交已撤销或所属持仓已作废，不能关联。',
    WEEK_CLOSED: '这一周已结束，请刷新到最新一周后再提交。',
    WEEKLY_CHECK_EXISTS: '本周已有周检记录，请改用修订。',
    WEEKLY_CHECK_QUICK_NOT_ALLOWED: '当前不满足零成交一键完成条件，请核对后使用完整周检。',
    IMPROVEMENT_ACTIVE_CONFLICT: '当前活跃改进项已变化，请刷新后再试。',
    IDEMPOTENCY_KEY_REUSED: '本次提交与原请求内容不一致，请重新确认后再提交。',
    IDEMPOTENCY_REQUEST_IN_PROGRESS: '上一次提交仍在处理中，请稍候。',
    DECISION_VALIDATION_FAILED: '请检查输入字段是否完整且符合要求。',
    NONEXISTENT_LOCAL_TIME: '所选时间在当前时区因夏令时切换不存在，请调整时间。',
    AMBIGUOUS_LOCAL_TIME: '所选时间在当前时区因夏令时回拨存在歧义，请调整时间。',
    TIMEZONE_REQUIRED: '请先在设置中确认你的个人时区，再提交决策记录。',
}

/**
 * Capability gate for DECISION_PRICE_EVIDENCE using the generated release contract
 * EffectiveCapabilityId and fail-closed normalization.
 */
export function isDecisionPriceEvidenceEnabled(
    capabilities: EffectiveCapabilities | EffectiveCapabilityInput,
): boolean {
    const normalized = normalizeEffectiveCapabilities(capabilities)
    return isEffectiveCapabilityEnabled(normalized, 'DECISION_PRICE_EVIDENCE')
}

export function getDisplayStateMeta(state: ImpulseDisplayState): {
    label: string
    tone: WorkbenchTone
} {
    return DISPLAY_STATE_META[state] ?? { label: state, tone: 'neutral' }
}

export function getContrarianAnswerLabel(answer: ContrarianAnswer | string): string {
    return CONTRARIAN_ANSWER_OPTIONS.find((item) => item.value === answer)?.label ?? answer
}

export function getMarketLabel(market: DecisionMarket | string): string {
    return MARKET_OPTIONS.find((item) => item.value === market)?.label ?? market
}

export function getIntendedActionLabel(action: IntendedAction | string): string {
    return INTENDED_ACTION_OPTIONS.find((item) => item.value === action)?.label ?? action
}

export function getTriggerTypeLabel(trigger: TriggerType | string): string {
    return TRIGGER_TYPE_OPTIONS.find((item) => item.value === trigger)?.label ?? trigger
}

export function getJudgementLabel(judgement: ReviewJudgement | null | undefined): string {
    if (!judgement) return '未判断'
    return REVIEW_JUDGEMENT_OPTIONS.find((item) => item.value === judgement)?.label ?? judgement
}

export function getChangeKindLabel(kind: string): string {
    return CHANGE_KIND_LABELS[kind] ?? kind
}

export function getTradeEventTypeLabel(eventType: string): string {
    return TRADE_EVENT_TYPE_LABELS[eventType] ?? eventType
}

export function getLinkInactiveReasonLabel(reason: TradeLinkInactiveReason | null | undefined): string {
    if (!reason) return '关联成交已失效'
    return LINK_INACTIVE_REASON_LABELS[reason] ?? '关联成交已失效'
}

export function getDefaultCurrencyForMarket(market: DecisionMarket): DecisionPriceCurrency {
    if (market === 'HK') return 'HKD'
    if (market === 'CRYPTO') return 'USDT'
    return 'USD'
}

export function formatDecimalString(value: string | null | undefined): string {
    if (!value) return '—'
    const trimmed = value.trim()
    if (!trimmed) return '—'
    const negative = trimmed.startsWith('-')
    const unsigned = negative ? trimmed.slice(1) : trimmed
    const [integer, fraction = ''] = unsigned.split('.')
    const grouped = integer.replace(/\B(?=(\d{3})+(?!\d))/g, ',')
    const trimmedFraction = fraction.replace(/0+$/, '')
    const formatted = `${grouped}.${trimmedFraction.padEnd(2, '0')}`
    return negative ? `-${formatted}` : formatted
}

export function formatDecisionDateTime(iso: string | null | undefined, timeZone: string): string {
    if (!iso) return '—'
    const parsed = new Date(iso)
    if (Number.isNaN(parsed.getTime())) return iso
    return new Intl.DateTimeFormat('zh-CN', {
        timeZone,
        year: 'numeric',
        month: '2-digit',
        day: '2-digit',
        hour: '2-digit',
        minute: '2-digit',
        hourCycle: 'h23',
    }).format(parsed)
}

export function formatTodayInTimeZone(timeZone: string, now: Date = new Date()): string {
    const parts = new Intl.DateTimeFormat('en-CA', {
        timeZone,
        year: 'numeric',
        month: '2-digit',
        day: '2-digit',
    }).formatToParts(now)
    const get = (type: string) => parts.find((part) => part.type === type)?.value ?? ''
    return `${get('year')}-${get('month')}-${get('day')}`
}

/**
 * Formats a backend-supplied week_start (YYYY-MM-DD) into a 7-day range without
 * touching the browser's local timezone.
 */
export function formatWeekRangeLabel(weekStart: string, timezone: string): string {
    const match = /^(\d{4})-(\d{2})-(\d{2})$/.exec(weekStart.trim())
    if (!match) return timezone ? `${weekStart}（${timezone}）` : weekStart
    const year = Number(match[1])
    const month = Number(match[2])
    const day = Number(match[3])
    const endDate = new Date(Date.UTC(year, month - 1, day + 6))
    const endY = String(endDate.getUTCFullYear()).padStart(4, '0')
    const endM = String(endDate.getUTCMonth() + 1).padStart(2, '0')
    const endD = String(endDate.getUTCDate()).padStart(2, '0')
    const range = `${weekStart} 至 ${endY}-${endM}-${endD}`
    return timezone ? `${range}（${timezone}）` : range
}

export function formatCooldownRemaining(cooldownUntilIso: string, nowMs: number = Date.now()): string {
    const targetMs = Date.parse(cooldownUntilIso)
    if (Number.isNaN(targetMs)) return '冷静期状态未知'
    const diffMs = targetMs - nowMs
    if (diffMs <= 0) return '冷静期已结束'
    const totalMinutes = Math.ceil(diffMs / 60_000)
    const days = Math.floor(totalMinutes / (60 * 24))
    const hours = Math.floor((totalMinutes % (60 * 24)) / 60)
    const minutes = totalMinutes % 60
    if (days > 0) {
        return hours > 0 ? `剩余 ${days} 天 ${hours} 小时` : `剩余 ${days} 天`
    }
    if (hours > 0) {
        return minutes > 0 ? `剩余 ${hours} 小时 ${minutes} 分钟` : `剩余 ${hours} 小时`
    }
    return `剩余 ${minutes} 分钟`
}

export function formatRatioPercent(ratio: number | null | undefined): string | null {
    if (typeof ratio !== 'number' || !Number.isFinite(ratio)) return null
    const pct = ratio <= 1 ? ratio * 100 : ratio
    return `${Math.round(pct)}%`
}

export interface MirrorReviewBreakdownItem {
    key: string
    label: string
    count: number
    ratioLabel: string | null
}

export interface MirrorReviewPresentation {
    reviewedTotal: number
    showRatios: boolean
    sampleNote: string
    items: MirrorReviewBreakdownItem[]
    unreviewedCount: number
    lateReviewedCount: number
    executedDuringCooldownCount: number
}

export function formatMirrorReviewSummary(
    counts: ReviewCounts,
    minSampleForRatio: number = DECISION_MIN_SAMPLE_FOR_RATIO,
): MirrorReviewPresentation {
    const threshold = Math.max(minSampleForRatio, 1)
    const showRatios = counts.reviewed_total >= threshold && counts.ratios != null
    const ratioFor = (key: string): string | null => {
        if (!showRatios || !counts.ratios) return null
        return formatRatioPercent(counts.ratios[key])
    }

    const items: MirrorReviewBreakdownItem[] = [
        { key: 'abandoned', label: '已放弃', count: counts.abandoned, ratioLabel: ratioFor('abandoned') },
        { key: 'executed', label: '已执行（已关联）', count: counts.executed, ratioLabel: ratioFor('executed') },
        {
            key: 'executed_pending_link',
            label: '已执行（待关联）',
            count: counts.executed_pending_link,
            ratioLabel: ratioFor('executed_pending_link'),
        },
        {
            key: 'executed_link_inactive',
            label: '关联已失效',
            count: counts.executed_link_inactive,
            ratioLabel: null,
        },
    ]

    const sampleNote = counts.reviewed_total === 0
        ? '尚无已复核样本。'
        : showRatios
            ? `已复核样本 ${counts.reviewed_total} 次（已达 ${threshold} 次门槛；未复核单列不计入分母）。`
            : `已复核样本 ${counts.reviewed_total} 次（不足 ${threshold} 次，仅显示次数，不计算比率）。`

    return {
        reviewedTotal: counts.reviewed_total,
        showRatios,
        sampleNote,
        items,
        unreviewedCount: counts.unreviewed,
        lateReviewedCount: counts.late_reviewed,
        executedDuringCooldownCount: counts.executed_during_cooldown,
    }
}

export interface PriceOutcomePresentation {
    days: 7 | 30
    title: string
    sampleCount: number
    knownCount: number
    showRatios: boolean
    countsText: string
    ratiosText: string | null
    manualCountNote: string | null
    sampleNote: string
}

export function formatPriceOutcomeSummary(
    outcome: PriceOutcomeSummary,
    minSampleForRatio: number = DECISION_MIN_SAMPLE_FOR_RATIO,
): PriceOutcomePresentation {
    const threshold = Math.max(minSampleForRatio, 1)
    const knownCount = outcome.up + outcome.down + outcome.flat
    const showRatios = knownCount >= threshold && outcome.ratios != null
    const countsText = `上涨 ${outcome.up} · 下跌 ${outcome.down} · 持平 ${outcome.flat} · 未知 ${outcome.unknown}`

    let ratiosText: string | null = null
    if (showRatios && outcome.ratios) {
        const parts: string[] = []
        const upPct = formatRatioPercent(outcome.ratios.up)
        const downPct = formatRatioPercent(outcome.ratios.down)
        const flatPct = formatRatioPercent(outcome.ratios.flat)
        if (upPct) parts.push(`上涨 ${upPct}`)
        if (downPct) parts.push(`下跌 ${downPct}`)
        if (flatPct) parts.push(`持平 ${flatPct}`)
        if (parts.length > 0) {
            ratiosText = `${parts.join(' · ')}（已知样本 ${knownCount} 次）`
        }
    }

    const manualCountNote = outcome.manual_count > 0
        ? `其中手动填价 ${outcome.manual_count} 次`
        : null

    const sampleNote = showRatios
        ? `已放弃样本 ${outcome.sample_count} 次，已知方向 ${knownCount} 次`
        : `已放弃样本 ${outcome.sample_count} 次（已知方向 ${knownCount} 次，不足 ${threshold} 次仅显示数量）`

    return {
        days: outcome.days,
        title: `放弃后 ${outcome.days} 天`,
        sampleCount: outcome.sample_count,
        knownCount,
        showRatios,
        countsText,
        ratiosText,
        manualCountNote,
        sampleNote,
    }
}

export function isMirrorEmpty(mirror: MirrorOut): boolean {
    return (
        mirror.past_impulses.length === 0
        && mirror.related_trades.length === 0
        && !mirror.active_improvement
        && (!mirror.price_outcomes || mirror.price_outcomes.length === 0)
    )
}

export function formatMirrorCollapsedSummary(mirror: MirrorOut): string {
    const totalImpulses = mirror.past_impulses.length
    const reviewedTotal = mirror.review_counts.reviewed_total
    if (totalImpulses === 0 && mirror.related_trades.length === 0) {
        return mirror.active_improvement
            ? '这个标的暂无过往冲动；展开查看当前活跃改进项'
            : '这个标的暂无过往冲动与成交记录'
    }
    if (totalImpulses === 0) {
        return `这个标的暂无过往冲动，有 ${mirror.related_trades.length} 笔近期成交`
    }
    return `这个标的有 ${totalImpulses} 次冲动，${reviewedTotal} 次已复核`
}

/**
 * Spec §7.1: 价格判定旁边始终标出“依据第 N 版”（impulse_version_no）。
 * 当前版本号大于 N 时，提示“此后的修订未参与判定”。
 */
export function evaluationBasisLabel(
    evaluation: Pick<PriceEvaluationOut, 'impulse_version_no'>,
    currentVersionNo: number,
): string {
    const base = `依据第 ${evaluation.impulse_version_no} 版`
    if (currentVersionNo > evaluation.impulse_version_no) {
        return `${base}（当前第 ${currentVersionNo} 版，此后的修订未参与判定）`
    }
    return base
}

export function formatPriceEvaluationKind(kind: string): string {
    if (kind === 'BETTER_PRICE') return '等待后是否出现更好价格'
    if (kind === 'OUTCOME_7D') return '7 天后方向'
    if (kind === 'OUTCOME_30D') return '30 天后方向'
    return kind
}

export interface PriceEvaluationResultPresentation {
    label: string
    detail: string | null
    /** Always neutral or warning — never profit/loss colors per §7.1 */
    tone: 'neutral' | 'warning'
}

export function formatPriceEvaluationResult(
    result: string,
    reasonCode: string = '',
): PriceEvaluationResultPresentation {
    switch (result) {
        case 'TOUCHED':
            return { label: '已触及', detail: null, tone: 'neutral' }
        case 'NOT_TOUCHED':
            return { label: '未触及', detail: null, tone: 'neutral' }
        case 'UP':
            return { label: '上涨', detail: null, tone: 'neutral' }
        case 'DOWN':
            return { label: '下跌', detail: null, tone: 'neutral' }
        case 'FLAT':
            return { label: '持平（±0.5% 内）', detail: null, tone: 'neutral' }
        case 'UNKNOWN':
            return {
                label: '未知',
                detail: PRICE_REASON_CODE_LABELS[reasonCode] ?? (reasonCode || '数据不足，暂无法判定'),
                tone: 'warning',
            }
        default:
            return { label: result || '未知', detail: reasonCode || null, tone: 'neutral' }
    }
}

export function formatPriceReasonCode(reasonCode: string): string {
    return PRICE_REASON_CODE_LABELS[reasonCode] ?? reasonCode
}

export function resolvePriceEvidenceWatermark(evidence: ImpulsePriceEvidenceOut): {
    lastSuccessAt: string | null
    lastError: string | null
} {
    const firstWatermark = evidence.watermark ?? evidence.watermarks?.[0] ?? null
    const latestSuccessFromList = evidence.watermarks
        ?.map((item) => item.last_success_at)
        .filter((value): value is string => typeof value === 'string' && value.length > 0)
        .sort()
        .at(-1) ?? null
    const firstErrorFromList = evidence.watermarks
        ?.map((item) => item.last_error)
        .find((value): value is string => typeof value === 'string' && value.length > 0) ?? null

    return {
        lastSuccessAt: evidence.watermark?.last_success_at
            ?? evidence.last_success_at
            ?? latestSuccessFromList
            ?? firstWatermark?.last_success_at
            ?? null,
        lastError: evidence.watermark?.last_error
            ?? evidence.last_error
            ?? firstErrorFromList
            ?? firstWatermark?.last_error
            ?? null,
    }
}

export function formatManualPriceSummary(row: ManualPriceOut, timeZone: string): string {
    const recorded = formatDecisionDateTime(row.recorded_at, timeZone)
    if (row.kind === 'TOUCH_CONFIRMATION') {
        const resultLabel = row.touch_result === 'TOUCHED' ? '已触及' : '未触及'
        const pricePart = row.price ? `（参考 ${formatDecimalString(row.price)} ${row.currency}）` : ''
        return `本人确认 ${resultLabel}${pricePart} · 手动 · ${row.source_note} · ${recorded}`
    }
    return `${formatDecimalString(row.price)} ${row.currency} · 手动 · ${row.source_note} · ${recorded}`
}

/**
 * Splits WeeklyCurrentOut's impulses_due / impulses_overdue into disjoint overdue
 * (cooldown_until < week.starts_at) and current-week due lists.
 */
export function splitWeeklyImpulsesDue(
    data: Pick<WeeklyCurrentOut, 'impulses_due' | 'impulses_overdue'>,
): { overdue: ImpulseSummary[]; currentWeek: ImpulseSummary[] } {
    const overdue = data.impulses_overdue ?? []
    const overdueIds = new Set(overdue.map((item) => item.public_id))
    const currentWeek = (data.impulses_due ?? []).filter((item) => !overdueIds.has(item.public_id))
    return { overdue, currentWeek }
}

export function formatQuickBlockerReason(reason: string): string {
    return QUICK_BLOCKER_LABELS[reason] ?? reason
}

export function isWeekClosedError(error: unknown): boolean {
    return error instanceof ApiRequestError && error.code === 'WEEK_CLOSED'
}

export function formatDecisionApiError(error: unknown, fallback: string = '操作失败，请重试'): string {
    if (error instanceof ApiRequestError) {
        if (error.code === 'DECISION_VALIDATION_FAILED') {
            if (error.message && error.message !== error.code) {
                return error.message
            }
            return DECISION_ERROR_MESSAGES.DECISION_VALIDATION_FAILED
        }
        if (error.code && DECISION_ERROR_MESSAGES[error.code]) {
            const localized = DECISION_ERROR_MESSAGES[error.code]
            if (
                error.code === 'WEEKLY_CHECK_QUICK_NOT_ALLOWED'
                && error.message
                && error.message !== error.code
                && error.message !== localized
            ) {
                return `${localized}（${error.message}）`
            }
            return localized
        }
        if (error.message) return error.message
    }
    if (error instanceof Error && error.message) return error.message
    return fallback
}

export function minusMinutesIso(iso: string, minutes: number): string {
    const ms = Date.parse(iso)
    if (Number.isNaN(ms)) return iso
    return new Date(ms - minutes * 60_000).toISOString()
}
