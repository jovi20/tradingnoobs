import assert from 'node:assert/strict'
import test from 'node:test'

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
