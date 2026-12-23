import { expect, test, type Page } from '@playwright/test'
import type {
    PositionResearchLinkItem,
    ResearchBriefDetailResponse,
    ResearchBriefSummary,
    ResearchExecutionCheckItem,
} from '../lib/api/research'
import { guardOpenApiWriteRequest } from './openapi-mock-guard'

const briefSummary: ResearchBriefSummary = {
    id: '2026-12-14-morning',
    date: '2026-12-14',
    coverage_date: '2026-12-11',
    session: 'morning',
    type: 'morning',
    revision: 1,
    label: '晨报',
    title: '美股晨报｜甲守住支撑，乙溢价超 45% 不追',
    summary: '甲守住支撑，乙暂不加仓。',
    structured: true,
    published_at: '2026-12-14T07:00:00+08:00',
    archive_path: '/brief/2026-12-14-morning',
    archive_url: 'https://finhub.101465.xyz/brief/2026-12-14-morning',
    source_path: 'brief/2026-12-14-morning.md',
    content_sha256: 'a'.repeat(64),
    call: {
        claim: '甲守住支撑，乙溢价超 45% 暂不加仓。',
        confidence: 'medium',
        confidence_label: '中',
        basis: '溢价已触及 46.65% 禁追线。',
        falsifier: '美东收盘甲跌破支撑记未兑现。',
        verdict: 'hit',
        verdict_label: '兑现',
        reviewed_at: '2026-12-15',
        review: '甲收盘守住支撑，乙纪律单独核对。',
    },
}

const briefDetail: ResearchBriefDetailResponse = {
    ...briefSummary,
    schema_version: 'finhub.feed.v1',
    source_system: 'FINHUB',
    source_revision: '387dd9d',
    generated_at: '2026-12-14T04:17:00Z',
    fetched_at: '2026-12-14T04:18:00Z',
    archive_base_url: 'https://finhub.101465.xyz',
    stale: false,
    content_markdown: '# 美股晨报｜甲守住支撑，乙溢价超 45% 不追\n\n核心纪律：不追高溢价。',
    prev: null,
    next: null,
}

const truthPositionPublicId = 'pos-truth-stage2-1'

const lifecyclePayload = {
    data: {
        position_summary: {
            public_id: truthPositionPublicId,
            route_public_id: truthPositionPublicId,
            title: 'SKHY · 做多',
            side: 'LONG',
            status: 'OPEN',
            account: {
                public_id: 'acct-secret-1',
                label: 'IBKR_MAIN_PRIVATE',
            },
            asset: {
                symbol: 'SKHY',
                asset_label: 'SKHY',
                instrument_label: '现货',
            },
            opened_at: '2026-12-14T14:30:00Z',
            quantity_opened: 10,
            quantity_closed: 0,
            open_quantity: 10,
            average_open_price: 128.5,
            total_fees: 1.25,
            realized_pnl_gross: 0,
            realized_pnl_net: 0,
            base_currency: 'USD',
            pnl_basis: {
                cost_basis_method: 'FIFO',
                realized_definition: '净已实现',
                unrealized_definition: '不展示未实现估值',
                fee_treatment: '计入净盈亏',
                fx_treatment: '原币种',
            },
        },
        review_status: 'OPEN',
        thesis_block: {
            source_event_public_id: 'ev-open-1',
            thesis: '盘中反弹追高买入',
            invalidation_rule: '溢价超过 45% 不追',
            planned_exit_rule: '跌破支撑减仓',
            sizing_rationale: '手工录入',
            checklist_snapshot: [],
        },
        lifecycle_thread: {
            nodes: [
                {
                    node_public_id: 'ev-open-1',
                    node_type: 'OPEN',
                    occurred_at: '2026-12-14T14:30:00Z',
                    title: '开仓买入',
                    summary: '盘中看到反弹忍不住加仓',
                    quantities: { quantity: 10, price: 128.5, currency: 'USD' },
                },
            ],
        },
        result_summary: {
            headline: '持有中 · 10 股',
            summary: '尚未平仓，不以未实现盈亏评判决策质量。',
            key_numbers: [
                { label: '持仓数量', value: '10' },
                { label: '均价', value: '$128.5' },
            ],
        },
        execution_quality: {
            execution_quality: 'FAIR',
            checklist_miss_count: 1,
        },
        emotion_path: { points: [] },
        ledger_summary: {
            account_currency: 'USD',
            cash_effects: [],
            total_fees: 1.25,
            total_dividends: 0,
            total_adjustments: 0,
        },
        evidence_list: {
            items: [],
        },
        ai_sidecar: {
            items: [],
        },
    },
    meta: {
        as_of: '2026-12-14T16:00:00Z',
        freshness: 'FRESH',
        coverage: 'FULL',
        completeness: 'COMPLETE',
        source_refs: [],
    },
}

async function installStage2Mocks(page: Page) {
    const links: PositionResearchLinkItem[] = []
    const checks: ResearchExecutionCheckItem[] = []
    const linkPayloads: Array<Record<string, unknown>> = []
    const checkPayloads: Array<Record<string, unknown>> = []
    const openApiViolations: string[] = []
    let comparePayloads: Array<{ profile_ids: string[]; text: string }> = []

    await page.addInitScript(() => localStorage.setItem('tradingnoobs_token', 'stage2-test-token'))
    await page.route('**/api/**', async (route) => {
        const url = new URL(route.request().url())
        const path = url.pathname
        const method = route.request().method()
        if (
            !(await guardOpenApiWriteRequest(route, url, {
                allowUnmatchedPaths: ['/api/personal/ai/compare'],
                violations: openApiViolations,
            }))
        ) {
            return
        }
        const reply = (body: unknown, status = 200) =>
            route.fulfill({
                status,
                contentType: 'application/json',
                body: status === 204 ? '' : JSON.stringify(body),
            })

        if (path === '/api/auth/me') {
            return reply({
                id: 1,
                public_id: 'user-1',
                email: 'private-owner@example.invalid',
                role: 'user',
                timezone: 'Asia/Shanghai',
                status: 'ACTIVE',
                is_active: true,
            })
        }
        if (path === '/api/settings') {
            return reply({ id: 1, user_id: 1, theme: 'light' })
        }
        if (path === `/api/trading-positions/${truthPositionPublicId}/lifecycle`) {
            return reply(lifecyclePayload)
        }
        if (path === `/api/positions/${truthPositionPublicId}`) {
            return reply({ detail: 'Not found' }, 404)
        }
        if (path === '/api/positions') {
            return reply([
                {
                    id: 1,
                    public_id: truthPositionPublicId,
                    truth_position_public_id: truthPositionPublicId,
                    symbol: 'SKHY',
                    direction: 'LONG',
                    status: 'OPEN',
                    opened_at: '2026-12-14T14:30:00Z',
                },
            ])
        }
        if (path === '/api/research/index') {
            return reply({
                status: 'READY',
                source_system: 'FINHUB',
                schema_version: 'finhub.feed.v1',
                source_revision: '387dd9d',
                generated_at: '2026-12-14T04:17:00Z',
                fetched_at: '2026-12-14T04:18:00Z',
                archive_base_url: 'https://finhub.101465.xyz',
                stale: false,
                error_message: null,
                counts: { total: 1, with_call: 1, structured: 1, pending_review: 0, read_only: 0, verdicts: { hit: 1 } },
                latest: briefSummary,
                briefs: [briefSummary],
            })
        }
        if (path === '/api/research/briefs/2026-12-14-morning') {
            return reply(briefDetail)
        }
        if (path === `/api/research/positions/${truthPositionPublicId}/links` && method === 'GET') {
            return reply(links)
        }
        if (path === `/api/research/positions/${truthPositionPublicId}/links` && method === 'POST') {
            const body = route.request().postDataJSON()
            linkPayloads.push(body)
            const created: PositionResearchLinkItem = {
                public_id: `link-${links.length + 1}`,
                trading_position_public_id: truthPositionPublicId,
                position_event_public_id: body.position_event_public_id ?? null,
                source_system: 'FINHUB',
                brief_id: body.brief_id,
                brief_date: '2026-12-14',
                coverage_date: '2026-12-11',
                source_revision: '387dd9d',
                brief_title: briefSummary.title,
                archive_url: briefSummary.archive_url,
                published_at: briefSummary.published_at,
                excerpt: body.excerpt,
                locator: body.locator ?? null,
                personal_plan: body.personal_plan ?? null,
                timing_status: 'RETROACTIVE',
                is_plan_retroactive: Boolean(body.personal_plan),
                target_trade_time: '2026-12-14T14:30:00Z',
                linked_at: '2026-12-14T18:00:00Z',
                created_at: '2026-12-14T18:00:00Z',
                updated_at: '2026-12-14T18:00:00Z',
            }
            links.unshift(created)
            return reply(created, 201)
        }
        if (path === '/api/research/checks' && method === 'GET') {
            return reply(checks)
        }
        if (path === '/api/research/checks' && method === 'POST') {
            const body = route.request().postDataJSON()
            checkPayloads.push(body)
            const created: ResearchExecutionCheckItem = {
                public_id: `chk-${checks.length + 1}`,
                source_system: 'FINHUB',
                brief_id: body.brief_id,
                brief_date: '2026-12-14',
                coverage_date: '2026-12-11',
                source_revision: '387dd9d',
                subject_label: body.subject_label ?? null,
                excerpt: body.excerpt,
                personal_plan: body.personal_plan ?? null,
                plan_timing: body.plan_timing ?? 'PRE_TRADE',
                execution_status: body.execution_status,
                reflection_note: body.reflection_note ?? null,
                next_improvement: body.next_improvement ?? null,
                linked_position_public_ids: body.linked_position_public_ids ?? [],
                checked_at: '2026-12-14T18:05:00Z',
                created_at: '2026-12-14T18:05:00Z',
                updated_at: '2026-12-14T18:05:00Z',
            }
            checks.unshift(created)
            return reply(created, 201)
        }
        if (path === '/api/research/cross-review/preview' && method === 'POST') {
            const body = route.request().postDataJSON()
            return reply({
                prompt_text: body.check_public_id
                    ? '## 盘后执行核对\n- 实际执行判定：按纪律观望（零成交）\n- 对应报告：2026-12-14-morning'
                    : '## 一、脱敏交易事实\n- 标的：SKHY（方向：LONG）\n## 二、关联的 Finhub 研究片段\n- 时序：事后补记',
                included_fields: ['标的/市场/方向/状态', '关联的 Finhub 研究片段与时序标记'],
                excluded_fields: ['交易账户名称与券商标识', '账户净资产与现金余额', '用户邮箱与登录凭据'],
                evidence_refs: [
                    {
                        kind: body.check_public_id ? 'execution_check' : 'position',
                        ref_id: body.check_public_id || truthPositionPublicId,
                        label: body.check_public_id ? '2026-12-14-morning · 按纪律观望' : 'SKHY (LONG · OPEN)',
                    },
                ],
            })
        }
        if (path === '/api/personal/ai/profiles' && method === 'GET') {
            return reply([
                {
                    id: 'openai',
                    label: 'GPT 复盘',
                    configured: true,
                    enabled: true,
                    endpoint: 'https://api.openai.com/v1',
                    model: 'gpt-6.3-astra',
                    source: '',
                    protocol: 'responses',
                    effort: 'medium',
                },
                {
                    id: 'gemini',
                    label: 'Gemini 交叉审阅',
                    configured: true,
                    enabled: true,
                    endpoint: 'https://aiplatform.googleapis.com/v1/publishers/google',
                    model: 'gemini-4-carbon',
                    source: '',
                    protocol: 'gemini',
                    effort: 'medium',
                },
            ])
        }
        if (path === '/api/personal/ai/compare' && method === 'POST') {
            const body = route.request().postDataJSON()
            comparePayloads.push(body)
            return reply({
                results: [
                    {
                        profile_id: 'openai',
                        label: 'GPT 复盘',
                        model: 'gpt-6.3-astra',
                        protocol: 'responses',
                        effort: 'medium',
                        ok: true,
                        message: '**GPT 结论**：研究纪律明确，但属于事后补记，下一次下单前需先写禁追线。',
                        error: null,
                        duration_ms: 2100,
                        usage: { input_tokens: 320, output_tokens: 140, reasoning_tokens: 0, total_tokens: 460 },
                    },
                    {
                        profile_id: 'gemini',
                        label: 'Gemini 交叉审阅',
                        model: 'gemini-4-carbon',
                        protocol: 'gemini',
                        effort: 'medium',
                        ok: true,
                        message: '**Gemini 结论**：执行偏离源于盘中情绪波动，建议把溢价阈值设为硬门槛。',
                        error: null,
                        duration_ms: 2450,
                        usage: { input_tokens: 315, output_tokens: 128, reasoning_tokens: 92, total_tokens: 535 },
                    },
                ],
            })
        }
        return reply({ detail: `Unexpected request: ${method} ${path}` }, 404)
    })
    return {
        getComparePayloads: () => comparePayloads,
        getLinkPayloads: () => linkPayloads,
        getCheckPayloads: () => checkPayloads,
        getOpenApiViolations: () => openApiViolations,
    }
}

async function assertNoHorizontalOverflow(page: Page) {
    const fits = await page.evaluate(() => document.documentElement.scrollWidth <= window.innerWidth)
    expect(fits).toBe(true)
}

test('position lifecycle links Finhub excerpt and runs desensitized GPT x Gemini cross-review', async ({ page }) => {
    const { getComparePayloads } = await installStage2Mocks(page)
    await page.goto(`/positions/${truthPositionPublicId}`)

    const section = page.getByTestId('position-research-section')
    await expect(section).toBeVisible()
    await section.getByRole('button', { name: '关联研究' }).click()
    await expect(page.getByTestId('position-research-link-form')).toBeVisible()

    await page.getByRole('button', { name: '填入当时判断' }).click()
    await page.getByLabel('本人计划 / 执行纪律（选填）').fill('原计划不追高，盘中情绪失控买入')
    await page.getByRole('button', { name: '保存研究关联' }).click()

    await expect(section.getByText('事后补记', { exact: true })).toBeVisible()
    await expect(section.getByText('计划属事后补记')).toBeVisible()
    await expect(section.getByText('甲守住支撑，乙溢价超 45% 暂不加仓。')).toBeVisible()

    await section.getByRole('button', { name: 'GPT × Gemini 交叉复盘' }).click()
    const panel = page.getByTestId('cross-review-panel')
    await expect(panel).toBeVisible()
    await expect(panel.getByText('交易账户名称与券商标识')).toBeVisible()

    const promptValue = await panel.locator('textarea').inputValue()
    expect(promptValue).toContain('SKHY')
    expect(promptValue).not.toContain('IBKR_MAIN_PRIVATE')
    expect(promptValue).not.toContain('private-owner@example.invalid')

    await panel.getByRole('button', { name: /一键交叉复盘（2 个模型）/ }).click()
    const results = panel.getByTestId('cross-review-results')
    await expect(results).toBeVisible()
    await expect(results.getByText('GPT 复盘')).toBeVisible()
    await expect(results.getByText('Gemini 交叉审阅')).toBeVisible()
    await expect(results.getByText(/合计 460 tok/)).toBeVisible()
    await expect(results.getByText(/思考 92/)).toBeVisible()

    expect(getComparePayloads().length).toBe(1)
    expect(getComparePayloads()[0].profile_ids).toEqual(['openai', 'gemini'])
    await assertNoHorizontalOverflow(page)
})

test('brief detail records zero-trade execution check and runs cross-review', async ({ page }) => {
    await installStage2Mocks(page)
    await page.goto('/research/2026-12-14-morning')

    const checkSection = page.getByTestId('brief-execution-check-section')
    await expect(checkSection).toBeVisible()

    await checkSection.getByRole('button', { name: '记录盘后核对' }).click()
    await expect(page.getByTestId('execution-check-form')).toBeVisible()

    await page.getByLabel('核对标的 / 主题（选填）').fill('乙标的溢价纪律')
    await page.getByLabel('本人原定计划（选填）').fill('溢价超 45% 坚决不追')
    await page.getByLabel('盘后自检说明（选填）').fill('盘中拉升时管住了手，零成交。')
    await page.getByLabel('下一次可验证改进（选填，1 条具体规则）').fill('维持盘前写禁追线习惯')
    await page.getByRole('button', { name: '保存盘后核对' }).click()

    await expect(checkSection.getByText('按纪律观望（零成交）')).toBeVisible()
    await expect(checkSection.getByText('零成交核对')).toBeVisible()
    await expect(checkSection.getByText('乙标的溢价纪律')).toBeVisible()

    await checkSection.getByRole('button', { name: 'GPT × Gemini 复盘' }).click()
    const panel = checkSection.getByTestId('cross-review-panel')
    await expect(panel).toBeVisible()
    await panel.getByRole('button', { name: /一键交叉复盘（2 个模型）/ }).click()
    await expect(panel.getByTestId('cross-review-results')).toBeVisible()
    await expect(panel.getByText('GPT 结论')).toBeVisible()
    await expect(panel.getByText('Gemini 结论')).toBeVisible()
    await assertNoHorizontalOverflow(page)
})

test('brief detail saves POST_HOC execution check with all optional fields empty (OpenAPI validated)', async ({ page }) => {
    const { getCheckPayloads, getOpenApiViolations } = await installStage2Mocks(page)
    await page.goto('/research/2026-12-14-morning')

    const checkSection = page.getByTestId('brief-execution-check-section')
    await expect(checkSection).toBeVisible()

    await checkSection.getByRole('button', { name: '记录盘后核对' }).click()
    const form = page.getByTestId('execution-check-form')
    await expect(form).toBeVisible()

    // Select POST_HOC ("事后补记") and leave every optional input blank.
    await form.getByRole('button', { name: '事后补记' }).click()
    await form.getByRole('button', { name: '保存盘后核对' }).click()

    await expect(form).toBeHidden()
    await expect(checkSection.getByText('事后补记')).toBeVisible()
    await expect(checkSection.getByText('按纪律观望（零成交）')).toBeVisible()

    expect(getOpenApiViolations()).toEqual([])
    expect(getCheckPayloads()).toHaveLength(1)
    expect(getCheckPayloads()[0]).toMatchObject({
        brief_id: '2026-12-14-morning',
        plan_timing: 'POST_HOC',
        execution_status: 'NO_ACTION_PLANNED',
        subject_label: '',
        personal_plan: '',
        reflection_note: '',
        next_improvement: '',
        linked_position_public_ids: [],
    })
    await assertNoHorizontalOverflow(page)
})

test('position lifecycle saves handwritten research excerpt with locator and personal_plan empty (OpenAPI validated)', async ({ page }) => {
    const { getLinkPayloads, getOpenApiViolations } = await installStage2Mocks(page)
    await page.goto(`/positions/${truthPositionPublicId}`)

    const section = page.getByTestId('position-research-section')
    await expect(section).toBeVisible()
    await section.getByRole('button', { name: '关联研究' }).click()
    const form = page.getByTestId('position-research-link-form')
    await expect(form).toBeVisible()

    // Handwrite excerpt directly without clicking quick-fill (so locator stays empty) and leave personal_plan empty.
    await page.getByLabel('冻结保存的研究原文片段（必填）').fill('手写摘录：溢价超 45% 不追高')
    await page.getByRole('button', { name: '保存研究关联' }).click()

    await expect(form).toBeHidden()
    await expect(section.getByText('手写摘录：溢价超 45% 不追高')).toBeVisible()

    expect(getOpenApiViolations()).toEqual([])
    expect(getLinkPayloads()).toHaveLength(1)
    expect(getLinkPayloads()[0]).toMatchObject({
        brief_id: '2026-12-14-morning',
        excerpt: '手写摘录：溢价超 45% 不追高',
        locator: '',
        personal_plan: '',
    })
    await assertNoHorizontalOverflow(page)
})
