import assert from 'node:assert/strict'
import test from 'node:test'

import { ApiRequestError } from '../lib/api/core.ts'
import {
    evaluationBasisLabel,
    formatCooldownRemaining,
    formatDecisionApiError,
    formatDecimalString,
    formatMirrorCollapsedSummary,
    formatMirrorReviewSummary,
    formatPriceEvaluationKind,
    formatPriceEvaluationResult,
    formatPriceOutcomeSummary,
    formatQuickBlockerReason,
    formatWeekRangeLabel,
    getDisplayStateMeta,
    getLinkInactiveReasonLabel,
    isDecisionPriceEvidenceEnabled,
    isMirrorEmpty,
    isWeekClosedError,
    splitWeeklyImpulsesDue,
} from '../lib/adapters/decisions.ts'
import type { MirrorOut, PriceOutcomeSummary, ReviewCounts } from '../lib/api/decisions.ts'
import { normalizeEffectiveCapabilities } from '../lib/effective-capabilities.ts'

test('display states map to calm Chinese labels and keep ABANDONED neutral', () => {
    assert.deepEqual(getDisplayStateMeta('COOLING'), { label: '冷静中', tone: 'warning' })
    assert.deepEqual(getDisplayStateMeta('AWAITING_REVIEW'), { label: '待复核', tone: 'review' })
    assert.deepEqual(getDisplayStateMeta('ABANDONED'), { label: '已放弃', tone: 'neutral' })
    assert.deepEqual(getDisplayStateMeta('EXECUTED'), { label: '已执行', tone: 'neutral' })
    assert.deepEqual(getDisplayStateMeta('EXECUTED_LINK_INACTIVE'), { label: '已执行（关联失效）', tone: 'warning' })
    assert.deepEqual(getDisplayStateMeta('EXECUTED_PENDING_LINK'), { label: '已执行 · 待关联', tone: 'warning' })
    assert.deepEqual(getDisplayStateMeta('ARCHIVED_UNREVIEWED'), { label: '已归档（未复核）', tone: 'neutral' })
    assert.deepEqual(getDisplayStateMeta('WITHDRAWN'), { label: '已撤回', tone: 'neutral' })
})

test('mirror review counts suppress ratios when reviewed_total < 10 and keep unreviewed separate', () => {
    const smallCounts: ReviewCounts = {
        abandoned: 5,
        executed: 3,
        executed_link_inactive: 1,
        executed_pending_link: 1,
        unreviewed: 4,
        late_reviewed: 1,
        executed_during_cooldown: 2,
        reviewed_total: 9,
        ratios: { abandoned: 0.56, executed: 0.33, executed_pending_link: 0.11 },
    }
    const belowThreshold = formatMirrorReviewSummary(smallCounts, 10)
    assert.equal(belowThreshold.showRatios, false)
    assert.equal(belowThreshold.unreviewedCount, 4)
    assert.equal(belowThreshold.lateReviewedCount, 1)
    assert.equal(belowThreshold.executedDuringCooldownCount, 2)
    assert.equal(belowThreshold.items.every((item) => item.ratioLabel === null), true)
    assert.match(belowThreshold.sampleNote, /不足 10 次/)

    const largeCounts: ReviewCounts = {
        ...smallCounts,
        abandoned: 6,
        reviewed_total: 10,
        ratios: { abandoned: 0.6, executed: 0.3, executed_pending_link: 0.1 },
    }
    const atThreshold = formatMirrorReviewSummary(largeCounts, 10)
    assert.equal(atThreshold.showRatios, true)
    assert.equal(atThreshold.items.find((item) => item.key === 'abandoned')?.ratioLabel, '60%')
    assert.equal(atThreshold.items.find((item) => item.key === 'executed')?.ratioLabel, '30%')
    assert.equal(atThreshold.items.find((item) => item.key === 'executed_pending_link')?.ratioLabel, '10%')

    const nullRatiosAtThreshold = formatMirrorReviewSummary({ ...largeCounts, ratios: null }, 10)
    assert.equal(nullRatiosAtThreshold.showRatios, false)
    assert.equal(nullRatiosAtThreshold.items.every((item) => item.ratioLabel === null), true)
})

test('price outcome summary suppresses ratios below 10 known samples and lists manual_count separately', () => {
    const smallOutcome: PriceOutcomeSummary = {
        days: 7,
        sample_count: 11,
        up: 4,
        down: 3,
        flat: 2,
        unknown: 2,
        ratios: null,
        manual_count: 2,
    }
    const smallView = formatPriceOutcomeSummary(smallOutcome, 10)
    assert.equal(smallView.knownCount, 9)
    assert.equal(smallView.showRatios, false)
    assert.equal(smallView.ratiosText, null)
    assert.equal(smallView.countsText, '上涨 4 · 下跌 3 · 持平 2 · 未知 2')
    assert.equal(smallView.manualCountNote, '其中手动填价 2 次')

    const largeOutcome: PriceOutcomeSummary = {
        days: 30,
        sample_count: 12,
        up: 5,
        down: 4,
        flat: 1,
        unknown: 2,
        ratios: { up: 0.5, down: 0.4, flat: 0.1 },
        manual_count: 0,
    }
    const largeView = formatPriceOutcomeSummary(largeOutcome, 10)
    assert.equal(largeView.knownCount, 10)
    assert.equal(largeView.showRatios, true)
    assert.equal(largeView.ratiosText, '上涨 50% · 下跌 40% · 持平 10%（已知样本 10 次）')
    assert.equal(largeView.manualCountNote, null)
})

test('evaluationBasisLabel cites impulse_version_no and flags subsequent revisions when current > N', () => {
    assert.equal(evaluationBasisLabel({ impulse_version_no: 2 }, 2), '依据第 2 版')
    assert.equal(
        evaluationBasisLabel({ impulse_version_no: 1 }, 3),
        '依据第 1 版（当前第 3 版，此后的修订未参与判定）',
    )
})

test('price evaluation labels cover all outcomes and UNKNOWN reasons without profit/loss tones', () => {
    assert.equal(formatPriceEvaluationKind('BETTER_PRICE'), '等待后是否出现更好价格')
    assert.equal(formatPriceEvaluationKind('OUTCOME_7D'), '7 天后方向')
    assert.equal(formatPriceEvaluationKind('OUTCOME_30D'), '30 天后方向')

    for (const result of ['TOUCHED', 'NOT_TOUCHED', 'UP', 'DOWN', 'FLAT']) {
        const meta = formatPriceEvaluationResult(result)
        assert.equal(meta.tone, 'neutral')
    }

    const unknownUnit = formatPriceEvaluationResult('UNKNOWN', 'UNIT_MISMATCH')
    assert.equal(unknownUnit.label, '未知')
    assert.equal(unknownUnit.tone, 'warning')
    assert.match(unknownUnit.detail ?? '', /计价单位不一致/)

    const unknownSplit = formatPriceEvaluationResult('UNKNOWN', 'SPLIT_IN_WINDOW')
    assert.match(unknownSplit.detail ?? '', /拆股/)

    const unknownIncomplete = formatPriceEvaluationResult('UNKNOWN', 'INCOMPLETE')
    assert.match(unknownIncomplete.detail ?? '', /日线不完整/)
})

test('week range label formats backend week_start across month and year boundaries without device timezone drift', () => {
    assert.equal(
        formatWeekRangeLabel('2026-12-14', 'Asia/Shanghai'),
        '2026-12-14 至 2026-12-20（Asia/Shanghai）',
    )
    assert.equal(
        formatWeekRangeLabel('2026-12-28', 'America/New_York'),
        '2026-12-28 至 2027-01-03（America/New_York）',
    )
})

test('link inactive reasons, cooldown remaining, and decimal formatting stay accurate', () => {
    assert.match(getLinkInactiveReasonLabel('REVERSED'), /REVERSAL/)
    assert.match(getLinkInactiveReasonLabel('POSITION_VOID'), /VOID/)
    assert.match(getLinkInactiveReasonLabel('MISSING'), /缺失/)

    assert.equal(formatCooldownRemaining('2026-12-20T10:00:00Z', Date.parse('2026-12-20T12:00:00Z')), '冷静期已结束')
    assert.equal(formatCooldownRemaining('2026-12-20T12:30:00Z', Date.parse('2026-12-20T10:00:00Z')), '剩余 2 小时 30 分钟')

    assert.equal(formatDecimalString('12500.50000000'), '12,500.50')
    assert.equal(formatDecimalString('0'), '0.00')
    assert.equal(formatDecimalString('999999999999.12345678'), '999,999,999,999.12345678')
})

test('DECISION_PRICE_EVIDENCE capability guard fails closed for missing, false, non-boolean, and inherited values', () => {
    assert.equal(isDecisionPriceEvidenceEnabled(undefined), false)
    assert.equal(isDecisionPriceEvidenceEnabled(null), false)
    assert.equal(isDecisionPriceEvidenceEnabled({}), false)
    assert.equal(isDecisionPriceEvidenceEnabled({ DECISION_PRICE_EVIDENCE: false }), false)
    assert.equal(isDecisionPriceEvidenceEnabled({ DECISION_PRICE_EVIDENCE: 'true' } as never), false)

    const inherited = Object.create({ DECISION_PRICE_EVIDENCE: true })
    assert.equal(isDecisionPriceEvidenceEnabled(inherited), false)

    const enabled = normalizeEffectiveCapabilities({ DECISION_PRICE_EVIDENCE: true })
    assert.equal(isDecisionPriceEvidenceEnabled(enabled), true)
    assert.equal(isDecisionPriceEvidenceEnabled(normalizeEffectiveCapabilities({})), false)
})

test('quick blocker codes and weekly due/overdue split match backend OpenAPI contract', () => {
    assert.match(formatQuickBlockerReason('TRADES_PRESENT'), /有效成交/)
    assert.match(formatQuickBlockerReason('IMPULSES_CREATED_THIS_WEEK'), /新建/)
    assert.match(formatQuickBlockerReason('IMPULSES_AWAITING_REVIEW'), /尚未复核/)
    assert.match(formatQuickBlockerReason('IMPROVEMENT_REPLACE_NOT_ALLOWED'), /沿用/)

    const overdueItem = { public_id: 'imp-old' } as never
    const currentItem = { public_id: 'imp-now' } as never
    const split = splitWeeklyImpulsesDue({
        impulses_due: [overdueItem, currentItem],
        impulses_overdue: [overdueItem],
    })
    assert.deepEqual(split.overdue, [overdueItem])
    assert.deepEqual(split.currentWeek, [currentItem])
})

test('empty mirror reports neutral summary without placeholder conclusions', () => {
    const emptyMirror: MirrorOut = {
        symbol: 'NVDA',
        market: 'US',
        generated_at: '2026-12-19T12:00:00Z',
        past_impulses: [],
        review_counts: {
            abandoned: 0,
            executed: 0,
            executed_link_inactive: 0,
            executed_pending_link: 0,
            unreviewed: 0,
            late_reviewed: 0,
            executed_during_cooldown: 0,
            reviewed_total: 0,
            ratios: null,
        },
        related_trades: [],
        related_trades_note: null,
        active_improvement: null,
        price_outcomes: null,
        min_sample_for_ratio: 10,
    }
    assert.equal(isMirrorEmpty(emptyMirror), true)
    assert.equal(formatMirrorCollapsedSummary(emptyMirror), '这个标的暂无过往冲动与成交记录')
})

test('error helpers localize WEEK_CLOSED, WEEKLY_CHECK_QUICK_NOT_ALLOWED, and specific validation reasons', () => {
    const weekClosed = new ApiRequestError(409, 'week closed', 'WEEK_CLOSED')
    assert.equal(isWeekClosedError(weekClosed), true)
    assert.match(formatDecisionApiError(weekClosed), /这一周已结束/)

    const quickDenied = new ApiRequestError(409, 'trades=1', 'WEEKLY_CHECK_QUICK_NOT_ALLOWED')
    assert.equal(isWeekClosedError(quickDenied), false)
    assert.match(formatDecisionApiError(quickDenied), /不满足零成交一键完成条件/)
    assert.match(formatDecisionApiError(quickDenied), /trades=1/)

    const backfillTimeError = new ApiRequestError(
        422,
        '补记发生时间必须早于当前时间且在 30 天内',
        'DECISION_VALIDATION_FAILED',
    )
    assert.equal(formatDecisionApiError(backfillTimeError), '补记发生时间必须早于当前时间且在 30 天内')

    const codeOnlyValidation = new ApiRequestError(422, 'DECISION_VALIDATION_FAILED', 'DECISION_VALIDATION_FAILED')
    assert.equal(formatDecisionApiError(codeOnlyValidation), '请检查输入字段是否完整且符合要求。')

    assert.match(
        formatDecisionApiError(new ApiRequestError(422, 'Local time does not exist', 'NONEXISTENT_LOCAL_TIME')),
        /夏令时切换不存在/,
    )
    assert.match(
        formatDecisionApiError(new ApiRequestError(422, 'Local time is ambiguous', 'AMBIGUOUS_LOCAL_TIME')),
        /夏令时回拨存在歧义/,
    )
    assert.match(
        formatDecisionApiError(new ApiRequestError(428, 'Timezone required', 'TIMEZONE_REQUIRED')),
        /个人时区/,
    )
})
