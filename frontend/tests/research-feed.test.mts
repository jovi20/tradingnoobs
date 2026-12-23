import assert from 'node:assert/strict'
import { readFileSync } from 'node:fs'
import { dirname, resolve } from 'node:path'
import test from 'node:test'
import { fileURLToPath } from 'node:url'

import {
    buildResearchIndexViewModel,
    formatCoverageLabel,
    formatPlanTimingLabel,
    formatPublishedMeta,
    formatRevisionBadge,
    formatUsageSummary,
    getExecutionStatusMeta,
    getTimingStatusMeta,
    hasMeaningfulReview,
    verdictToTone,
} from '../lib/adapters/research.ts'
import {
    parseInlineMarkdown,
    parseResearchMarkdown,
} from '../lib/adapters/research-markdown.ts'
import { resolveApiError } from '../lib/api/core.ts'
import { researchAPI } from '../lib/api/research.ts'

const testDir = dirname(fileURLToPath(import.meta.url))
const frontendRoot = resolve(testDir, '..')

function readSource(relativePath: string): string {
    return readFileSync(resolve(frontendRoot, relativePath), 'utf8')
}

test('research adapter maps verdicts, coverage, revisions and review text faithfully', () => {
    assert.equal(verdictToTone('hit'), 'positive')
    assert.equal(verdictToTone('partial'), 'warning')
    assert.equal(verdictToTone('mixed'), 'warning')
    assert.equal(verdictToTone('missed'), 'negative')
    assert.equal(verdictToTone('falsified'), 'negative')
    assert.equal(verdictToTone('pending'), 'neutral')
    assert.equal(verdictToTone('logged'), 'neutral')

    assert.equal(formatCoverageLabel('2026-12-11'), '覆盖美东 2026-12-11 周五')
    assert.equal(formatCoverageLabel(null), '美东覆盖日未知')
    assert.equal(formatPublishedMeta(null), '发布时间未知（仅日期）')
    assert.equal(formatRevisionBadge(1), null)
    assert.equal(formatRevisionBadge(2), '第 2 版')

    assert.equal(hasMeaningfulReview(null), false)
    assert.equal(hasMeaningfulReview({
        claim: '判断',
        confidence: 'medium',
        confidence_label: '中',
        basis: '依据',
        falsifier: '证伪',
        verdict: 'pending',
        verdict_label: '待核对',
        reviewed_at: null,
        review: '次日填',
    }), false)
    assert.equal(hasMeaningfulReview({
        claim: '判断',
        confidence: 'medium',
        confidence_label: '中',
        basis: '依据',
        falsifier: '证伪',
        verdict: 'missed',
        verdict_label: '未兑现',
        reviewed_at: '2026-12-14',
        review: '收盘反弹站上检验线。',
    }), true)

    const vm = buildResearchIndexViewModel({
        status: 'STALE',
        source_system: 'FINHUB',
        schema_version: 'finhub.feed.v1',
        source_revision: 'fcad11fa62ca6841998713ab620d77b816bcbdbc',
        generated_at: '2026-12-14T11:57:00Z',
        fetched_at: '2026-12-14T11:58:00Z',
        archive_base_url: 'https://finhub.101465.xyz',
        stale: true,
        error_message: '研究源暂时不可用',
        counts: { total: 45, with_call: 28, structured: 23, pending_review: 5, read_only: 17, verdicts: {} },
        latest: null,
        briefs: [],
    })
    assert.equal(vm.stale, true)
    assert.equal(vm.sourceRevisionShort, 'fcad11f')
    assert.equal(vm.counts?.total, 45)
    assert.equal(vm.counts?.readOnly, 17)
})

test('research markdown parser handles GFM tables and strips unsafe schemes/comments', () => {
    const sample = [
        '<!-- hidden -->',
        '# 标题',
        '',
        '## 行情速览',
        '',
        '|代码|收盘价|日涨跌|',
        '|---|---:|---:|',
        '|MU|$756.75|+6.62%|',
        '',
        '- **依据：**参考 [公告](https://example.com/a) 与 [bad](javascript:alert(1))',
        '- <script>alert(1)</script>',
    ].join('\n')

    const blocks = parseResearchMarkdown(sample)
    assert.equal(blocks[0]?.type, 'heading')
    assert.equal(blocks[1]?.type, 'heading')
    const table = blocks[2]
    assert.equal(table?.type, 'table')
    if (table?.type === 'table') {
        assert.deepEqual(table.alignments, ['left', 'right', 'right'])
        assert.equal(table.headers.length, 3)
        assert.equal(table.rows.length, 1)
    }

    const inline = parseInlineMarkdown('[ok](https://example.com) [bad](javascript:alert(1)) **依据：**正文')
    const links = inline.filter((n) => n.type === 'link')
    assert.equal(links.length, 1)
    assert.equal(links[0]?.type === 'link' ? links[0].href : '', 'https://example.com')
    assert.equal(inline.some((n) => n.type === 'strong'), true)
})

test('stage 2 research adapters map timing, execution status, plan timing, and usage honestly', () => {
    assert.equal(getTimingStatusMeta('AVAILABLE_BEFORE_TRADE').label, '事前可用')
    assert.equal(getTimingStatusMeta('AVAILABLE_BEFORE_TRADE').tone, 'positive')
    assert.equal(getTimingStatusMeta('RETROACTIVE').label, '事后补记')
    assert.equal(getTimingStatusMeta('RETROACTIVE').tone, 'warning')
    assert.equal(getTimingStatusMeta('UNKNOWN_TIMING').label, '时序未知')
    assert.equal(getTimingStatusMeta('UNKNOWN_TIMING').tone, 'neutral')

    assert.equal(getExecutionStatusMeta('NO_ACTION_PLANNED').label, '按纪律观望（零成交）')
    assert.equal(getExecutionStatusMeta('DEVIATED').tone, 'negative')
    assert.equal(getExecutionStatusMeta('FOLLOWED').tone, 'positive')

    assert.equal(formatPlanTimingLabel('PRE_TRADE'), '事前计划')
    assert.equal(formatPlanTimingLabel('POST_HOC'), '事后补记')

    assert.equal(formatUsageSummary(null), null)
    assert.equal(
        formatUsageSummary({ input_tokens: 410, output_tokens: 220, reasoning_tokens: 116, total_tokens: 746 }),
        '输入 410 · 输出 220 · 思考 116 · 合计 746 tok',
    )
})

test('research forms send empty strings instead of null for non-nullable fields and align maxLength with backend', () => {
    const checkSource = readSource('components/research/BriefExecutionCheckSection.tsx')
    const linkSource = readSource('components/research/PositionResearchSection.tsx')

    assert.doesNotMatch(checkSource, /subject_label:\s*subjectLabel\.trim\(\)\s*\|\|\s*null/)
    assert.doesNotMatch(checkSource, /personal_plan:\s*personalPlan\.trim\(\)\s*\|\|\s*null/)
    assert.doesNotMatch(checkSource, /reflection_note:\s*reflectionNote\.trim\(\)\s*\|\|\s*null/)
    assert.doesNotMatch(checkSource, /next_improvement:\s*nextImprovement\.trim\(\)\s*\|\|\s*null/)
    assert.match(checkSource, /id="check-subject"[\s\S]*?maxLength=\{80\}/)
    assert.match(checkSource, /id="check-reflection"[\s\S]*?maxLength=\{3000\}/)
    assert.match(checkSource, /id="check-improvement"[\s\S]*?maxLength=\{1000\}/)

    assert.doesNotMatch(linkSource, /locator:\s*locator\.trim\(\)\s*\|\|\s*null/)
    assert.doesNotMatch(linkSource, /personal_plan:\s*personalPlan\.trim\(\)\s*\|\|\s*null/)
    assert.doesNotMatch(linkSource, /personal_plan:\s*editPlan\.trim\(\)\s*\|\|\s*null/)
})

test('researchAPI serializes empty string optional fields cleanly on create and update', async () => {
    const originalFetch = globalThis.fetch
    const bodies: Array<Record<string, unknown>> = []
    globalThis.fetch = (async (_input: string | URL | Request, init?: RequestInit) => {
        bodies.push(JSON.parse(String(init?.body ?? '{}')) as Record<string, unknown>)
        return new Response(JSON.stringify({ public_id: 'ok-1' }), {
            status: 201,
            headers: { 'Content-Type': 'application/json' },
        })
    }) as typeof fetch

    try {
        await researchAPI.createCheck(
            {
                brief_id: '2026-12-14-morning',
                subject_label: '',
                excerpt: '事后补记核对',
                personal_plan: '',
                plan_timing: 'POST_HOC',
                execution_status: 'NO_ACTION_PLANNED',
                reflection_note: '',
                next_improvement: '',
                linked_position_public_ids: [],
            },
            'tok',
        )
        await researchAPI.createPositionLink(
            'pos-1',
            {
                brief_id: '2026-12-14-morning',
                excerpt: '原文摘录',
                locator: '',
                personal_plan: '',
            },
            'tok',
        )
    } finally {
        globalThis.fetch = originalFetch
    }

    assert.equal(bodies[0]?.subject_label, '')
    assert.equal(bodies[0]?.personal_plan, '')
    assert.equal(bodies[0]?.reflection_note, '')
    assert.equal(bodies[0]?.next_improvement, '')
    assert.equal(bodies[1]?.locator, '')
    assert.equal(bodies[1]?.personal_plan, '')
})

test('resolveApiError surfaces field names from FastAPI 422 validation error arrays', () => {
    assert.deepEqual(
        resolveApiError(
            {
                detail: [
                    { type: 'string_type', loc: ['body', 'subject_label'], msg: 'Invalid request value' },
                    { type: 'string_type', loc: ['body', 'personal_plan'], msg: 'Invalid request value' },
                ],
            },
            422,
        ),
        { message: '参数校验失败（subject_label、personal_plan）' },
    )

    assert.deepEqual(
        resolveApiError(
            {
                detail: [
                    { type: 'missing', loc: ['body', 'backfill', 'occurred_at'], msg: 'Field required' },
                ],
            },
            422,
        ),
        { message: '缺少必填字段（backfill.occurred_at）' },
    )

    assert.deepEqual(
        resolveApiError(
            {
                detail: [
                    { type: 'string_too_long', loc: ['body', 'subject_label'], msg: 'Invalid request value' },
                ],
            },
            422,
        ),
        { message: '内容超出长度限制（subject_label）' },
    )

    assert.deepEqual(
        resolveApiError(
            {
                detail: [
                    { type: 'datetime_from_date_parsing', loc: ['query', 'since'], msg: 'Invalid request value' },
                ],
            },
            422,
        ),
        { message: '日期或时间格式无效（since）' },
    )

    assert.deepEqual(
        resolveApiError(
            {
                detail: [
                    { type: 'model_type', loc: ['body'], msg: 'Invalid request value' },
                ],
            },
            422,
        ),
        { message: '参数校验失败' },
    )

    assert.deepEqual(
        resolveApiError(
            {
                detail: [
                    { loc: ['path', 'item_id'], msg: 'Custom validation detail' },
                ],
            },
            422,
        ),
        { message: 'Custom validation detail（item_id）' },
    )
})
