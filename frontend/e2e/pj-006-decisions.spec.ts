import { expect, test, type Page } from '@playwright/test'
import type {
    ImprovementOut,
    ImpulseDetail,
    ImpulseSummary,
    ManualPriceOut,
    WeeklyCheckDetail,
    WeeklyCurrentOut,
} from '../lib/api/decisions'
import { guardOpenApiWriteRequest } from './openapi-mock-guard'

function createMockDecisionState() {
    const week = {
        week_start: '2026-12-14',
        timezone: 'Asia/Shanghai',
        starts_at: '2026-12-13T16:00:00Z',
        ends_at: '2026-12-20T16:00:00Z',
    }
    const prevWeek = {
        week_start: '2026-12-07',
        timezone: 'Asia/Shanghai',
        starts_at: '2026-12-06T16:00:00Z',
        ends_at: '2026-12-13T16:00:00Z',
    }

    let activeImprovement: ImprovementOut = {
        public_id: 'impr-old-1',
        origin_weekly_check_public_id: 'wk-old-1',
        recorded_at: '2026-12-01T10:00:00Z',
        current: {
            public_id: 'impr-old-v1',
            version_no: 1,
            change_kind: 'CREATE',
            status: 'ACTIVE',
            text: '开盘前写好入场价，不看分时冲动下单',
            reason: '',
            superseded_by_public_id: null,
            recorded_at: '2026-12-01T10:00:00Z',
        },
        versions: [
            {
                public_id: 'impr-old-v1',
                version_no: 1,
                change_kind: 'CREATE',
                status: 'ACTIVE',
                text: '开盘前写好入场价，不看分时冲动下单',
                reason: '',
                superseded_by_public_id: null,
                recorded_at: '2026-12-01T10:00:00Z',
            },
        ],
    }

    const improvementsHistory: ImprovementOut[] = [activeImprovement]

    const pastAbandoned: ImpulseSummary = {
        public_id: 'imp-past-1',
        entry_mode: 'LIVE',
        backfill_reason: '',
        occurred_at: '2026-12-10T06:00:00Z',
        recorded_at: '2026-12-10T06:00:00Z',
        contrarian_answer: 'WOULD_NOT_BUY',
        version_no: 2,
        symbol: 'NVDA',
        market: 'US',
        intended_action: 'BUY',
        trigger_type: 'SURGE_CHASE',
        trigger_note: '',
        intent_note: '',
        seen_price: { price: '130.00', currency: 'USD', source: 'IBKR' },
        cooldown_until: '2026-12-11T06:00:00Z',
        status: 'ABANDONED',
        display_state: 'ABANDONED',
        judgement: 'RIGHT',
        review_note: '冷静后放弃追高',
        pending_link_note: '',
        link_count: 0,
        active_link_count: 0,
        reviewed_before_cooldown_end: false,
        is_late_reviewed: false,
    }

    let overdueImpulses: ImpulseSummary[] = [
        {
            public_id: 'imp-overdue-1',
            entry_mode: 'LIVE',
            backfill_reason: '',
            occurred_at: '2026-12-11T08:00:00Z',
            recorded_at: '2026-12-11T08:00:00Z',
            contrarian_answer: 'UNSURE',
            version_no: 1,
            symbol: 'MSFT',
            market: 'US',
            intended_action: 'ADD',
            trigger_type: 'NEWS',
            trigger_note: '',
            intent_note: '',
            seen_price: null,
            cooldown_until: '2026-12-12T08:00:00Z',
            status: 'OPEN',
            display_state: 'AWAITING_REVIEW',
            judgement: null,
            review_note: '',
            pending_link_note: '',
            link_count: 0,
            active_link_count: 0,
            reviewed_before_cooldown_end: null,
            is_late_reviewed: false,
        },
    ]

    const impulsesById = new Map<string, ImpulseDetail>()
    const impulseSummaries: ImpulseSummary[] = [pastAbandoned, ...overdueImpulses]
    let weeklyCheck: WeeklyCheckDetail | null = null
    const idempotencyKeys: Array<{ path: string; key: string | undefined }> = []
    const impulseCreatePayloads: Array<Record<string, unknown>> = []
    const openApiViolations: string[] = []
    let createdImpulseSeq = 0
    let priceEvidenceRequestCount = 0

    return {
        week,
        prevWeek,
        getActiveImprovement: () => activeImprovement,
        setActiveImprovement: (next: ImprovementOut) => {
            activeImprovement = next
            improvementsHistory.unshift(next)
        },
        improvementsHistory,
        impulsesById,
        impulseSummaries,
        getOverdueImpulses: () => overdueImpulses,
        clearOverdueImpulses: () => {
            const ids = overdueImpulses.map((item) => item.public_id)
            overdueImpulses = []
            return ids
        },
        getWeeklyCheck: () => weeklyCheck,
        setWeeklyCheck: (check: WeeklyCheckDetail | null) => {
            weeklyCheck = check
        },
        idempotencyKeys,
        impulseCreatePayloads,
        openApiViolations,
        nextImpulseId: () => {
            createdImpulseSeq += 1
            return `imp-new-${createdImpulseSeq}`
        },
        incPriceEvidenceRequests: () => {
            priceEvidenceRequestCount += 1
        },
        getPriceEvidenceRequestCount: () => priceEvidenceRequestCount,
    }
}

async function installDecisionMocks(page: Page) {
    const state = createMockDecisionState()
    await page.addInitScript(() => localStorage.setItem('tradingnoobs_token', 'pj006-e2e-token'))

    await page.route('**/api/**', async (route) => {
        const url = new URL(route.request().url())
        const pathname = url.pathname
        const method = route.request().method()
        if (!(await guardOpenApiWriteRequest(route, url, { violations: state.openApiViolations }))) {
            return
        }
        const reply = (body: unknown, status = 200) =>
            route.fulfill({
                status,
                contentType: 'application/json',
                body: JSON.stringify(body),
            })

        if (pathname === '/api/auth/me') {
            return reply({
                id: 1,
                public_id: 'user-owner',
                email: 'owner@example.invalid',
                role: 'user',
                timezone: 'Asia/Shanghai',
                status: 'ACTIVE',
                is_active: true,
            })
        }
        if (pathname === '/api/settings') {
            return reply({ id: 1, user_id: 1, theme: 'light', up_color: 'GREEN', display_currency: 'USD' })
        }
        if (pathname === '/api/positions' || pathname === '/api/journal' || pathname.startsWith('/api/journal/')) {
            return reply([])
        }
        if (pathname.startsWith('/api/decision-price-evidence/')) {
            state.incPriceEvidenceRequests()
            return reply({ detail: { code: 'FEATURE_DISABLED', message: 'Disabled in baseline' } }, 404)
        }
        if (pathname === '/api/decisions/impulses' && method === 'POST') {
            const body = route.request().postDataJSON()
            state.impulseCreatePayloads.push(body)
            state.idempotencyKeys.push({ path: pathname, key: route.request().headers()['idempotency-key'] })
            const id = state.nextImpulseId()
            const isBackfill = Boolean(body.backfill)
            const occurredAt = isBackfill ? '2026-12-18T10:00:00Z' : '2026-12-19T10:00:00Z'
            const cooldownUntil = '2026-12-20T10:00:00Z'
            const v1 = {
                public_id: `${id}-v1`,
                version_no: 1,
                change_kind: 'CREATE' as const,
                reason: '',
                symbol: body.symbol,
                market: body.market,
                intended_action: body.intended_action,
                trigger_type: body.trigger_type,
                trigger_note: body.trigger_note ?? '',
                intent_note: body.intent_note ?? '',
                seen_price: body.seen_price ?? null,
                cooldown_until: cooldownUntil,
                status: 'OPEN' as const,
                judgement: null,
                review_note: '',
                pending_link_note: '',
                links: [],
                recorded_at: '2026-12-19T10:00:00Z',
            }
            const detail: ImpulseDetail = {
                public_id: id,
                entry_mode: isBackfill ? 'BACKFILL' : 'LIVE',
                backfill_reason: body.backfill?.reason ?? '',
                occurred_at: occurredAt,
                recorded_at: '2026-12-19T10:00:00Z',
                contrarian_answer: body.contrarian_answer,
                current: v1,
                versions: [v1],
                display_state: 'COOLING',
                reviewed_before_cooldown_end: null,
                is_late_reviewed: false,
                manual_prices: [],
            }
            state.impulsesById.set(id, detail)
            state.impulseSummaries.unshift({
                public_id: id,
                entry_mode: isBackfill ? 'BACKFILL' : 'LIVE',
                backfill_reason: body.backfill?.reason ?? '',
                occurred_at: occurredAt,
                recorded_at: '2026-12-19T10:00:00Z',
                contrarian_answer: body.contrarian_answer,
                version_no: 1,
                symbol: body.symbol,
                market: body.market,
                intended_action: body.intended_action,
                trigger_type: body.trigger_type,
                trigger_note: body.trigger_note ?? '',
                intent_note: body.intent_note ?? '',
                seen_price: body.seen_price ?? null,
                cooldown_until: cooldownUntil,
                status: 'OPEN',
                display_state: 'COOLING',
                judgement: null,
                review_note: '',
                pending_link_note: '',
                link_count: 0,
                active_link_count: 0,
                reviewed_before_cooldown_end: null,
                is_late_reviewed: false,
            })
            return reply(detail, 201)
        }
        if (pathname === '/api/decisions/impulses' && method === 'GET') {
            const statusFilter = url.searchParams.get('status')
            const list = statusFilter
                ? state.impulseSummaries.filter((item) => item.status === statusFilter)
                : state.impulseSummaries
            return reply(list)
        }
        if (pathname === '/api/decisions/mirror' && method === 'GET') {
            const sym = (url.searchParams.get('symbol') || '').toUpperCase()
            const market = (url.searchParams.get('market') || 'US') as 'US' | 'HK' | 'CRYPTO' | 'OTHER'
            const matching = state.impulseSummaries.filter((item) => item.symbol === sym)
            return reply({
                symbol: sym,
                market,
                generated_at: '2026-12-19T10:01:00Z',
                past_impulses: matching,
                review_counts: {
                    abandoned: 1,
                    executed: 0,
                    executed_link_inactive: 0,
                    executed_pending_link: 0,
                    unreviewed: Math.max(matching.length - 1, 0),
                    late_reviewed: 0,
                    executed_during_cooldown: 0,
                    reviewed_total: 1,
                    ratios: null,
                },
                related_trades: [],
                related_trades_note: null,
                active_improvement: state.getActiveImprovement(),
                price_outcomes: null,
                min_sample_for_ratio: 10,
            })
        }
        if (pathname === '/api/decisions/impulses/imp-new-1' && method === 'GET') {
            const detail = state.impulsesById.get('imp-new-1')
            return detail ? reply(detail) : reply({ detail: { code: 'DECISION_NOT_FOUND', message: 'Not found' } }, 404)
        }
        if (pathname === '/api/decisions/impulses/imp-new-1/reviews' && method === 'POST') {
            const body = route.request().postDataJSON()
            state.idempotencyKeys.push({ path: pathname, key: route.request().headers()['idempotency-key'] })
            const detail = state.impulsesById.get('imp-new-1')!
            const nextVersion = {
                ...detail.current,
                public_id: `imp-v${detail.current.version_no + 1}`,
                version_no: detail.current.version_no + 1,
                change_kind: 'REVIEW' as const,
                reason: body.reason ?? '',
                status: body.outcome,
                judgement: body.judgement ?? null,
                review_note: body.review_note ?? '',
                pending_link_note: body.pending_link_note ?? '',
                recorded_at: '2026-12-19T11:00:00Z',
            }
            detail.current = nextVersion
            detail.versions.push(nextVersion)
            detail.display_state = body.outcome
            return reply(detail)
        }
        if (pathname === '/api/decisions/impulses/imp-new-1/manual-prices' && method === 'POST') {
            const body = route.request().postDataJSON()
            state.idempotencyKeys.push({ path: pathname, key: route.request().headers()['idempotency-key'] })
            const detail = state.impulsesById.get('imp-new-1')!
            const row: ManualPriceOut = {
                public_id: `mp-${detail.manual_prices.length + 1}`,
                impulse_public_id: detail.public_id,
                kind: body.kind,
                observed_date: body.observed_date,
                price: body.price ?? null,
                currency: body.currency,
                touch_result: body.touch_result ?? null,
                evaluation_public_id: null,
                source_note: body.source_note,
                revision_of: null,
                superseded_by: null,
                reason: '',
                withdrawn: false,
                recorded_at: '2026-12-19T11:05:00Z',
            }
            detail.manual_prices.push(row)
            return reply(row, 201)
        }
        if (pathname === '/api/decisions/weekly/current' && method === 'GET') {
            const overdue = state.getOverdueImpulses()
            const payload: WeeklyCurrentOut = {
                generated_at: '2026-12-19T12:00:00Z',
                week: state.week,
                check: state.getWeeklyCheck(),
                trades: [],
                pending_reasons: [],
                impulses_due: overdue,
                impulses_overdue: overdue,
                impulses_this_week: { total: 1, by_state: { EXECUTED_PENDING_LINK: 1 } },
                finhub_checks: [],
                finhub_next_improvements: [],
                journal_entries_count: 0,
                journal_entries: [],
                open_positions: [],
                latest_snapshots: {
                    generated_at: '2026-12-19T12:00:00Z',
                    stale_after_days: 7,
                    accounts: [],
                    subtotals: [],
                    missing_account_count: 0,
                    stale_account_count: 0,
                },
                unbooked: { pending_link_count: 1, note: '港股、期权、USDT 成交尚未入账' },
                active_improvement: state.getActiveImprovement(),
                quick_eligible: {
                    eligible: false,
                    blocking_reasons: ['IMPULSES_CREATED_THIS_WEEK', 'IMPULSES_AWAITING_REVIEW'],
                },
            }
            return reply(payload)
        }
        if (pathname === '/api/decisions/weekly' && method === 'GET') {
            return reply([
                { week: state.week, check: state.getWeeklyCheck(), missing: !state.getWeeklyCheck() },
                { week: state.prevWeek, check: null, missing: true },
            ])
        }
        if (pathname === '/api/decisions/impulses/archive-overdue' && method === 'POST') {
            state.idempotencyKeys.push({ path: pathname, key: route.request().headers()['idempotency-key'] })
            const archived = state.clearOverdueImpulses()
            return reply({
                week_start: state.week.week_start,
                archived_count: archived.length,
                archived_impulse_public_ids: archived,
            })
        }
        if (pathname === '/api/decisions/weekly' && method === 'POST') {
            const body = route.request().postDataJSON()
            state.idempotencyKeys.push({ path: pathname, key: route.request().headers()['idempotency-key'] })
            if (body.mode === 'QUICK_NO_CHANGE') {
                return reply(
                    {
                        detail: {
                            code: 'WEEKLY_CHECK_QUICK_NOT_ALLOWED',
                            message: 'impulses_this_week=1',
                        },
                        error: {
                            code: 'WEEKLY_CHECK_QUICK_NOT_ALLOWED',
                            message: 'impulses_this_week=1',
                            request_id: 'req-weekly-quick-denied',
                            status_code: 409,
                        },
                    },
                    409,
                )
            }
            if (body.improvement?.action === 'REPLACE') {
                const nextImpr: ImprovementOut = {
                    public_id: 'impr-new-2',
                    origin_weekly_check_public_id: 'wk-cur-1',
                    recorded_at: '2026-12-19T12:10:00Z',
                    current: {
                        public_id: 'impr-new-2-v1',
                        version_no: 1,
                        change_kind: 'CREATE',
                        status: 'ACTIVE',
                        text: body.improvement.text,
                        reason: '',
                        superseded_by_public_id: null,
                        recorded_at: '2026-12-19T12:10:00Z',
                    },
                    versions: [
                        {
                            public_id: 'impr-new-2-v1',
                            version_no: 1,
                            change_kind: 'CREATE',
                            status: 'ACTIVE',
                            text: body.improvement.text,
                            reason: '',
                            superseded_by_public_id: null,
                            recorded_at: '2026-12-19T12:10:00Z',
                        },
                    ],
                }
                state.setActiveImprovement(nextImpr)
            }
            const ver = {
                public_id: 'wk-cur-v1',
                version_no: 1,
                change_kind: 'CREATE' as const,
                reason: '',
                status: 'COMPLETED' as const,
                completion_mode: body.mode,
                went_well: body.went_well ?? '',
                recurring_issue: body.recurring_issue ?? '',
                improvement_public_id: state.getActiveImprovement().public_id,
                summary_snapshot: { trades_count: 0 },
                recorded_at: '2026-12-19T12:10:00Z',
            }
            const check: WeeklyCheckDetail = {
                public_id: 'wk-cur-1',
                week: state.week,
                recorded_at: '2026-12-19T12:10:00Z',
                current: ver,
                versions: [ver],
            }
            state.setWeeklyCheck(check)
            return reply(check, 201)
        }
        if (pathname === '/api/decisions/improvements' && method === 'GET') {
            return reply({
                active: state.getActiveImprovement(),
                history: state.improvementsHistory,
            })
        }
        return reply({ detail: `Unexpected request: ${method} ${pathname}` }, 404)
    })

    return state
}

async function assertNoOverflowAndInkToken(page: Page, headingName?: string) {
    const noOverflow = await page.evaluate(
        () => document.documentElement.scrollWidth <= window.innerWidth,
    )
    expect(noOverflow).toBe(true)
    if (headingName) {
        const style = await page.getByRole('heading', { name: headingName, exact: true }).evaluate((el) => ({
            color: getComputedStyle(el).color,
            token: getComputedStyle(document.documentElement).getPropertyValue('--tn-ink').trim(),
        }))
        expect(style.color.replace(/[,\s]/g, '')).toBe(`rgb(${style.token.replace(/\s/g, '')})`)
    }
}

test('contrarian prompt, impulse save with mirror, cooldown review, manual price fallback, and fail-closed price evidence gate', async ({ page }) => {
    const state = await installDecisionMocks(page)
    await page.goto('/decisions/new')

    await expect(page.getByRole('heading', { name: '如果今天没涨，我还会买吗？', exact: true })).toBeVisible()
    await assertNoOverflowAndInkToken(page, '如果今天没涨，我还会买吗？')

    const noButton = page.getByRole('button', { name: /不会/ })
    const box = await noButton.boundingBox()
    expect(box && box.height >= 44).toBe(true)
    await noButton.click()

    // Action & trigger chips must not be preselected.
    const actionButtons = page.getByRole('group', { name: /想做什么/ }).getByRole('button')
    const triggerButtons = page.getByRole('group', { name: /触发类型/ }).getByRole('button')
    expect(await actionButtons.evaluateAll((els) => els.every((el) => el.getAttribute('aria-pressed') === 'false'))).toBe(true)
    expect(await triggerButtons.evaluateAll((els) => els.every((el) => el.getAttribute('aria-pressed') === 'false'))).toBe(true)

    await page.locator('#impulse-symbol').fill('NVDA')
    await page.getByRole('button', { name: '买入', exact: true }).click()
    await page.getByRole('button', { name: '暴涨追入', exact: true }).click()

    // Expand optional details to fill seen price + source.
    await page.getByRole('button', { name: /更多选项/ }).click()
    await page.getByLabel('看到的价格').fill('132.50')
    await page.getByLabel('价格来源').fill('IBKR 盘口')

    // Sticky CTA must sit above MobileBottomNav on mobile 390px.
    const viewport = page.viewportSize()
    if (viewport && viewport.width < 768) {
        const fitsAboveNav = await page.getByTestId('impulse-sticky-bar').evaluate((bar) => {
            const nav = document.querySelector('nav.fixed')
            if (!nav || !nav.getClientRects().length) return true
            return bar.getBoundingClientRect().bottom <= nav.getBoundingClientRect().top + 1
        })
        expect(fitsAboveNav).toBe(true)
    }
    await assertNoOverflowAndInkToken(page)

    await page.getByRole('button', { name: /先等待/ }).click()
    await expect(page.getByRole('heading', { name: '已进入冷静期', exact: true })).toBeVisible()
    expect(state.idempotencyKeys[0]?.key).toBeTruthy()

    // Read-only mirror defaults to collapsed single-line summary and expands on click.
    const mirrorBtn = page.getByRole('button', { name: /这个标的有 2 次冲动，1 次已复核/ })
    await expect(mirrorBtn).toHaveAttribute('aria-expanded', 'false')
    await mirrorBtn.click()
    await expect(page.getByText(/不足 10 次，仅显示次数，不计算比率/)).toBeVisible()
    await expect(page.getByText('开盘前写好入场价，不看分时冲动下单')).toBeVisible()

    // Detail page: fail-closed PriceEvidencePanel gate + manual price fallback + cooldown review.
    await page.getByRole('link', { name: '查看详情 / 复核' }).click()
    await expect(page.getByRole('heading', { name: 'NVDA', exact: true })).toBeVisible()
    await assertNoOverflowAndInkToken(page, 'NVDA')

    // In JOURNAL_BASELINE Next.js app, DECISION_PRICE_EVIDENCE is disabled: panel hidden & 0 API calls.
    await expect(page.getByText('系统日线价格证据')).toHaveCount(0)
    expect(state.getPriceEvidenceRequestCount()).toBe(0)

    // Core manual price fallback works regardless of capability flag.
    await page.getByRole('button', { name: /添加手动价格/ }).click()
    await page.locator('#manual-price-value').fill('128.40')
    await page.locator('#manual-price-source').fill('IBKR 历史日线')
    await page.getByRole('button', { name: '保存手动记录', exact: true }).click()
    await expect(page.getByText(/128\.40 USD · 手动 · IBKR 历史日线/)).toBeVisible()

    // Cooldown review -> EXECUTED_PENDING_LINK.
    await page.getByRole('button', { name: '复核结果', exact: true }).click()
    await page.getByRole('button', { name: /已执行 · 待关联/ }).click()
    await page.locator('#review-pending-link-note').fill('港股，记账未开放')
    await page.getByRole('button', { name: '事后看对', exact: true }).click()
    await page.getByRole('button', { name: '保存复核结果', exact: true }).click()
    await expect(page.getByText('待关联说明：港股，记账未开放')).toBeVisible()

    // Version history drawer shows append-only v1 & v2.
    await page.getByRole('button', { name: /版本历史（第 2 版）/ }).click()
    await expect(page.getByText('首次复核')).toBeVisible()
    await expect(page.getByText('创建')).toBeVisible()
    await assertNoOverflowAndInkToken(page)
})

test('zero-trade weekly check rejects quick complete with blockers, archives overdue impulses, and replaces active improvement', async ({ page }) => {
    await installDecisionMocks(page)
    await page.goto('/decisions/weekly')

    await expect(page.getByRole('heading', { name: '每周纪律检查', exact: true })).toBeVisible()
    await assertNoOverflowAndInkToken(page, '每周纪律检查')

    await expect(page.getByText('不满足条件', { exact: true })).toBeVisible()
    await expect(page.getByText('本周新建了冲动记录')).toBeVisible()
    await expect(page.getByText('存在尚未复核的到期冲动')).toBeVisible()

    // Clicking quick complete shows backend 409 denial reason.
    await page.getByRole('button', { name: '零成交一键完成', exact: true }).click()
    await expect(page.getByText(/当前不满足零成交一键完成条件/)).toBeVisible()

    // One-click archive overdue impulses.
    await page.getByRole('button', { name: '一键归档过期未复核', exact: true }).click()
    await expect(page.getByText(/已一键归档 1 条过期未复核冲动/)).toBeVisible()
    await expect(page.getByRole('button', { name: '一键归档过期未复核', exact: true })).toHaveCount(0)

    // Save full weekly check & replace unique active improvement.
    await page.locator('#weekly-went-well').fill('忍住了暴涨追高')
    await page.locator('#weekly-recurring-issue').fill('盘中容易盯分时')
    await page.getByRole('button', { name: /替换为新改进项/ }).click()
    await page.locator('#weekly-new-improvement-text').fill('暴涨超过 5% 当天不追买，先冷静 24 小时')
    await page.getByRole('button', { name: '保存本周周检', exact: true }).click()

    await expect(page.getByText(/本周周检已保存/)).toBeVisible()
    await expect(page.getByText('暴涨超过 5% 当天不追买，先冷静 24 小时').first()).toBeVisible()
    await expect(page.getByText('未周检', { exact: true }).first()).toBeVisible()
    await assertNoOverflowAndInkToken(page, '每周纪律检查')
})

test('mobile bottom nav replaces daily with decisions while keeping daily reachable by direct link', async ({ page }) => {
    await installDecisionMocks(page)
    await page.goto('/decisions')

    await expect(page.getByRole('heading', { name: '先停一下，再回看决定', exact: true })).toBeVisible()
    await assertNoOverflowAndInkToken(page, '先停一下，再回看决定')

    const viewport = page.viewportSize()
    if (viewport && viewport.width < 768) {
        // Spec §7.4 & §11 Q2: 5 tabs on mobile bottom nav; /decisions replaces /daily.
        await expect(page.locator('nav.fixed a')).toHaveCount(5)
        await expect(page.locator('nav.fixed a[href="/decisions"]')).toHaveCount(1)
        await expect(page.locator('nav.fixed a[href="/daily"]')).toHaveCount(0)
        // Direct link to /daily still works.
        await page.goto('/daily')
    } else {
        await expect(page.locator('a[href="/decisions"]:visible').first()).toBeVisible()
        await page.locator('a[href="/daily"]:visible').first().click()
    }

    const days = page.locator('main button[aria-pressed]')
    await expect(days.first()).toBeVisible()
    expect(await days.count()).toBeGreaterThanOrEqual(28)
    await assertNoOverflowAndInkToken(page)
})

test('impulse minimal required input (all optional fields empty) and backfill mode pass OpenAPI validation', async ({ page }) => {
    const state = await installDecisionMocks(page)

    // 1. Minimal required fields only: do not open or fill any optional inputs.
    await page.goto('/decisions/new')
    await page.getByRole('button', { name: /说不准/ }).click()
    await page.locator('#impulse-symbol').fill('AAPL')
    await page.getByRole('button', { name: '买入', exact: true }).click()
    await page.getByRole('button', { name: '新闻', exact: true }).click()
    await page.getByRole('button', { name: /先等待/ }).click()

    await expect(page.getByRole('heading', { name: '已进入冷静期', exact: true })).toBeVisible()
    expect(state.openApiViolations).toEqual([])
    expect(state.impulseCreatePayloads[0]).toMatchObject({
        contrarian_answer: 'UNSURE',
        symbol: 'AAPL',
        market: 'US',
        intended_action: 'BUY',
        trigger_type: 'NEWS',
        trigger_note: '',
        intent_note: '',
        seen_price: null,
        cooldown_hours: 24,
        backfill: null,
    })

    // 2. Backfill mode with all other optional fields left empty.
    await page.goto('/decisions/new')
    await page.getByRole('button', { name: /不靠今天的价格变动也想做/ }).click()
    await page.locator('#impulse-symbol').fill('TSLA')
    await page.getByRole('button', { name: '加仓', exact: true }).click()
    await page.getByRole('button', { name: '暴涨追入', exact: true }).click()
    await page.getByRole('button', { name: /更多选项/ }).click()
    await page.getByLabel(/这是一条补记/).check()
    await page.locator('#impulse-backfill-reason').fill('盘中忘记先记，收盘后事后补记')
    await page.getByRole('button', { name: /先等待/ }).click()

    await expect(page.getByRole('heading', { name: '已进入冷静期', exact: true })).toBeVisible()
    expect(state.openApiViolations).toEqual([])
    expect(state.impulseCreatePayloads).toHaveLength(2)
    expect(state.impulseCreatePayloads[1]).toMatchObject({
        contrarian_answer: 'WOULD_BUY',
        symbol: 'TSLA',
        market: 'US',
        intended_action: 'ADD',
        trigger_type: 'SURGE_CHASE',
        trigger_note: '',
        intent_note: '',
        seen_price: null,
        backfill: {
            reason: '盘中忘记先记，收盘后事后补记',
        },
    })
    expect(typeof (state.impulseCreatePayloads[1].backfill as { occurred_at?: unknown })?.occurred_at).toBe('string')
    await assertNoOverflowAndInkToken(page)
})
