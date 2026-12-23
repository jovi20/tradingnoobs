// NODE_PATH="$PWD/frontend/node_modules" node deployment/personal/web/decisions.test.cjs /path/to/dist
const { chromium } = require('playwright')
const assert = require('node:assert/strict')
const path = require('node:path')
const { pathToFileURL } = require('node:url')

const WRITE_METHODS = new Set(['POST', 'PATCH', 'PUT'])
const validatorModuleUrl = pathToFileURL(
    path.resolve(__dirname, '../../../frontend/lib/testing/openapi-request-validator.mjs'),
).href

function makeInitialState() {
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
    const oldImprovement = {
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
    const pastAbandoned = {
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
    const overdueImpulse = {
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
    }
    return {
        week,
        prevWeek,
        activeImprovement: oldImprovement,
        improvementsHistory: [oldImprovement],
        impulsesById: new Map(),
        impulseSummaries: [pastAbandoned, overdueImpulse],
        overdueImpulses: [overdueImpulse],
        weeklyCheck: null,
        priceEvidenceRequests: 0,
    }
}

async function assertLayoutAndTokenColor(page, headingLocator) {
    const noOverflow = await page.evaluate(
        () => document.documentElement.scrollWidth <= window.innerWidth,
    )
    assert.ok(noOverflow, 'Page must not overflow horizontally')
    if (headingLocator) {
        const style = await headingLocator.evaluate(el => ({
            color: getComputedStyle(el).color,
            token: getComputedStyle(document.documentElement).getPropertyValue('--tn-ink').trim(),
        }))
        assert.equal(
            style.color.replace(/[,\s]/g, ''),
            `rgb(${style.token.replace(/\s/g, '')})`,
            'Heading should use semantic --tn-ink color token',
        )
    }
}

async function runFlow(browser, { width, height, priceEvidenceEnabled }, openApiValidator) {
    const page = await browser.newPage({ viewport: { width, height } })
    page.setDefaultTimeout(6000)
    const state = makeInitialState()
    const errors = []
    page.on('pageerror', err => errors.push(err.message))

    await page.route('**/*', async route => {
        const request = route.request()
        const url = new URL(request.url())
        const name = url.pathname
        const method = request.method()
        if (!name.startsWith('/api/')) {
            return route.fulfill({
                path: path.join(process.argv[2], name.startsWith('/static/') ? name : 'index.html'),
            })
        }
        const reply = (body, status = 200) =>
            route.fulfill({
                status,
                contentType: 'application/json',
                body: JSON.stringify(body),
            })

        if (WRITE_METHODS.has(method.toUpperCase())) {
            let parsedBody = undefined
            const rawBody = request.postData()
            if (rawBody !== null && rawBody !== '') {
                parsedBody = request.postDataJSON()
            }
            const validation = openApiValidator.validateOpenApiRequest({
                method,
                path: name,
                headers: request.headers(),
                query: url.searchParams,
                body: parsedBody,
                allowUnmatchedPaths: ['/api/auth/access-session'],
            })
            if (!validation.ok) {
                const failure = openApiValidator.formatOpenApiValidationFailure(validation)
                errors.push(failure)
                await reply({ detail: validation.errors }, 422)
                throw new Error(failure)
            }
        }

        if (name === '/api/auth/access-session') return reply({ access_token: 'spa-token' })
        if (name === '/api/auth/me') {
            return reply({
                id: 1,
                public_id: 'owner-1',
                role: 'admin',
                email: 'owner@example.invalid',
                timezone: 'Asia/Shanghai',
                status: 'ACTIVE',
                is_active: true,
            })
        }
        if (name === '/api/settings') return reply({ id: 1, user_id: 1, theme: 'light' })
        if (name === '/api/personal/capabilities') {
            return reply({
                BROKER_SYNC: false,
                MARKET: false,
                AI_INSIGHTS: false,
                PDF_EXPORT: false,
                RISK_CARDS: false,
                OPEN_REGISTRATION: false,
                DECISION_PRICE_EVIDENCE: priceEvidenceEnabled,
            })
        }
        if (name === '/api/decisions/impulses' && method === 'POST') {
            assert.ok(request.headers()['idempotency-key'], 'POST /impulses must carry Idempotency-Key')
            const body = request.postDataJSON()
            const id = 'imp-new-1'
            const occurredAt = '2026-12-19T10:00:00Z'
            const cooldownUntil = '2026-12-20T10:00:00Z'
            const v1 = {
                public_id: 'imp-v1',
                version_no: 1,
                change_kind: 'CREATE',
                reason: '',
                symbol: body.symbol,
                market: body.market,
                intended_action: body.intended_action,
                trigger_type: body.trigger_type,
                trigger_note: body.trigger_note || '',
                intent_note: body.intent_note || '',
                seen_price: body.seen_price || null,
                cooldown_until: cooldownUntil,
                status: 'OPEN',
                judgement: null,
                review_note: '',
                pending_link_note: '',
                links: [],
                recorded_at: occurredAt,
            }
            const detail = {
                public_id: id,
                entry_mode: 'LIVE',
                backfill_reason: '',
                occurred_at: occurredAt,
                recorded_at: occurredAt,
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
                entry_mode: 'LIVE',
                backfill_reason: '',
                occurred_at: occurredAt,
                recorded_at: occurredAt,
                contrarian_answer: body.contrarian_answer,
                version_no: 1,
                symbol: body.symbol,
                market: body.market,
                intended_action: body.intended_action,
                trigger_type: body.trigger_type,
                trigger_note: body.trigger_note || '',
                intent_note: body.intent_note || '',
                seen_price: body.seen_price || null,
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
        if (name === '/api/decisions/impulses' && method === 'GET') {
            return reply(state.impulseSummaries)
        }
        if (name === '/api/decisions/mirror' && method === 'GET') {
            const sym = (url.searchParams.get('symbol') || '').toUpperCase()
            const matching = state.impulseSummaries.filter(i => i.symbol === sym)
            return reply({
                symbol: sym,
                market: url.searchParams.get('market') || 'US',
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
                active_improvement: state.activeImprovement,
                price_outcomes: null,
                min_sample_for_ratio: 10,
            })
        }
        if (name === '/api/decisions/impulses/imp-new-1' && method === 'GET') {
            const detail = state.impulsesById.get('imp-new-1')
            return detail ? reply(detail) : reply({ detail: 'Not found' }, 404)
        }
        if (name === '/api/decisions/impulses/imp-new-1/reviews' && method === 'POST') {
            assert.ok(request.headers()['idempotency-key'], 'POST /reviews must carry Idempotency-Key')
            const body = request.postDataJSON()
            const detail = state.impulsesById.get('imp-new-1')
            const nextVersion = {
                ...detail.current,
                public_id: `imp-v${detail.current.version_no + 1}`,
                version_no: detail.current.version_no + 1,
                change_kind: 'REVIEW',
                reason: body.reason || '',
                status: body.outcome,
                judgement: body.judgement || null,
                review_note: body.review_note || '',
                pending_link_note: body.pending_link_note || '',
                recorded_at: '2026-12-19T11:00:00Z',
            }
            detail.current = nextVersion
            detail.versions.push(nextVersion)
            detail.display_state = body.outcome
            return reply(detail)
        }
        if (name === '/api/decisions/impulses/imp-new-1/manual-prices' && method === 'POST') {
            const body = request.postDataJSON()
            const detail = state.impulsesById.get('imp-new-1')
            const mp = {
                public_id: `mp-${detail.manual_prices.length + 1}`,
                impulse_public_id: detail.public_id,
                kind: body.kind,
                observed_date: body.observed_date,
                price: body.price,
                currency: body.currency,
                touch_result: body.touch_result,
                evaluation_public_id: null,
                source_note: body.source_note,
                revision_of: null,
                superseded_by: null,
                reason: '',
                withdrawn: false,
                recorded_at: '2026-12-19T11:05:00Z',
            }
            detail.manual_prices.push(mp)
            return reply(mp, 201)
        }
        if (name === '/api/decision-price-evidence/impulses/imp-new-1' && method === 'GET') {
            state.priceEvidenceRequests++
            if (!priceEvidenceEnabled) {
                return reply({ detail: { code: 'FEATURE_DISABLED', message: 'Disabled' } }, 404)
            }
            const evalRow = {
                public_id: 'eval-1',
                impulse_public_id: 'imp-new-1',
                kind: 'BETTER_PRICE',
                result: 'TOUCHED',
                reason_code: '',
                algorithm: 'touch.v1',
                impulse_version_no: 1,
                evaluation_snapshot: {
                    algorithm: 'touch.v1',
                    impulse_version_no: 1,
                    P: '132.50',
                    u: 'USD',
                    dir: 'BELOW',
                    d0: '2026-12-20',
                    d1: '2026-12-26',
                    touched_date: '2026-12-22',
                    touched_provider: 'dpe_yahoo',
                    used_bars: [
                        {
                            provider: 'dpe_yahoo',
                            trading_date: '2026-12-22',
                            high: '134.00',
                            low: '129.80',
                            close: '131.20',
                            currency: 'USD',
                            adjustment_mode: 'SPLIT_ADJ',
                            received_at: '2026-12-23T00:00:00Z',
                        },
                    ],
                },
                evaluated_at: '2026-12-23T00:05:00Z',
            }
            return reply({
                impulse_public_id: 'imp-new-1',
                latest: { BETTER_PRICE: evalRow },
                history: { BETTER_PRICE: [evalRow] },
                watermark: {
                    provider: 'dpe_yahoo',
                    last_success_at: '2026-12-23T00:00:00Z',
                    last_error: null,
                },
                last_success_at: '2026-12-23T00:00:00Z',
                last_error: null,
            })
        }
        if (name === '/api/decisions/weekly/current' && method === 'GET') {
            return reply({
                generated_at: '2026-12-19T12:00:00Z',
                week: state.week,
                check: state.weeklyCheck,
                trades: [],
                pending_reasons: [],
                impulses_due: state.overdueImpulses,
                impulses_overdue: state.overdueImpulses,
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
                active_improvement: state.activeImprovement,
                quick_eligible: {
                    eligible: false,
                    blocking_reasons: ['IMPULSES_CREATED_THIS_WEEK', 'IMPULSES_AWAITING_REVIEW'],
                },
            })
        }
        if (name === '/api/decisions/weekly' && method === 'GET') {
            return reply([
                { week: state.week, check: state.weeklyCheck, missing: !state.weeklyCheck },
                { week: state.prevWeek, check: null, missing: true },
            ])
        }
        if (name === '/api/decisions/impulses/archive-overdue' && method === 'POST') {
            const ids = state.overdueImpulses.map(item => item.public_id)
            state.overdueImpulses = []
            return reply({
                week_start: state.week.week_start,
                archived_count: ids.length,
                archived_impulse_public_ids: ids,
            })
        }
        if (name === '/api/decisions/weekly' && method === 'POST') {
            assert.ok(request.headers()['idempotency-key'], 'POST /weekly must carry Idempotency-Key')
            const body = request.postDataJSON()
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
                            request_id: 'req-quick-1',
                            status_code: 409,
                        },
                    },
                    409,
                )
            }
            if (body.improvement && body.improvement.action === 'REPLACE') {
                const nextImpr = {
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
                state.activeImprovement = nextImpr
                state.improvementsHistory.unshift(nextImpr)
            }
            const ver = {
                public_id: 'wk-cur-v1',
                version_no: 1,
                change_kind: 'CREATE',
                reason: '',
                status: 'COMPLETED',
                completion_mode: body.mode,
                went_well: body.went_well || '',
                recurring_issue: body.recurring_issue || '',
                improvement_public_id: state.activeImprovement ? state.activeImprovement.public_id : null,
                summary_snapshot: { trades_count: 0 },
                recorded_at: '2026-12-19T12:10:00Z',
            }
            state.weeklyCheck = {
                public_id: 'wk-cur-1',
                week: state.week,
                recorded_at: '2026-12-19T12:10:00Z',
                current: ver,
                versions: [ver],
            }
            return reply(state.weeklyCheck, 201)
        }
        if (name === '/api/decisions/improvements' && method === 'GET') {
            return reply({ active: state.activeImprovement, history: state.improvementsHistory })
        }
        return reply({ detail: `Unexpected request: ${method} ${name}` }, 404)
    })

    // 1. Contrarian prompt -> Impulse form -> Save -> Mirror
    await page.goto('https://journal.invalid/decisions/new')
    const contrarianHeading = page.getByRole('heading', { name: '如果今天没涨，我还会买吗？', exact: true })
    await contrarianHeading.waitFor()
    await assertLayoutAndTokenColor(page, contrarianHeading)
    const noBtn = page.getByRole('button', { name: /不会/ })
    const btnBox = await noBtn.boundingBox()
    assert.ok(btnBox && btnBox.height >= 44, 'Contrarian button height must be >= 44px')
    await noBtn.click()

    await page.locator('#impulse-symbol').fill('NVDA')
    await page.getByRole('button', { name: '买入', exact: true }).click()
    await page.getByRole('button', { name: '暴涨追入', exact: true }).click()

    const stickyBar = page.getByTestId('impulse-sticky-bar')
    await stickyBar.waitFor()
    if (width < 768) {
        const unobstructed = await stickyBar.evaluate(bar => {
            const nav = document.querySelector('nav.fixed')
            if (!nav || !nav.getClientRects().length) return true
            return bar.getBoundingClientRect().bottom <= nav.getBoundingClientRect().top + 1
        })
        assert.ok(unobstructed, 'Sticky primary CTA must sit strictly above MobileBottomNav on 390px')
    }
    await assertLayoutAndTokenColor(page, null)

    await page.getByRole('button', { name: /先等待/ }).click()
    const savedHeading = page.getByRole('heading', { name: '已进入冷静期', exact: true })
    await savedHeading.waitFor()
    await assertLayoutAndTokenColor(page, savedHeading)

    const mirrorToggle = page.getByRole('button', { name: /这个标的有 2 次冲动，1 次已复核/ })
    await mirrorToggle.waitFor()
    assert.equal(await mirrorToggle.getAttribute('aria-expanded'), 'false')
    await mirrorToggle.click()
    await page.getByText(/不足 10 次，仅显示次数，不计算比率/).waitFor()

    // 2. Detail page: price evidence gating + "依据第 N 版" + manual price + review -> EXECUTED_PENDING_LINK
    await page.getByRole('link', { name: '查看详情 / 复核' }).click()
    const detailHeading = page.getByRole('heading', { name: 'NVDA', exact: true })
    await detailHeading.waitFor()
    await assertLayoutAndTokenColor(page, detailHeading)

    if (!priceEvidenceEnabled) {
        assert.equal(await page.getByText('系统日线价格证据').count(), 0)
        assert.equal(state.priceEvidenceRequests, 0)
    } else {
        await page.getByRole('heading', { name: '系统日线价格证据', exact: true }).waitFor()
        await page.getByText('依据第 1 版', { exact: true }).waitFor()
        assert.ok(state.priceEvidenceRequests >= 1)
    }

    // Manual price works regardless of capability flag.
    await page.getByRole('button', { name: /添加手动价格/ }).click()
    await page.locator('#manual-price-value').fill('128.40')
    await page.locator('#manual-price-source').fill('IBKR 历史日线')
    await page.getByRole('button', { name: '保存手动记录', exact: true }).click()
    await page.getByText(/128\.40 USD · 手动 · IBKR 历史日线/).waitFor()

    // Review -> EXECUTED_PENDING_LINK (advances to v2).
    await page.getByRole('button', { name: '复核结果', exact: true }).click()
    await page.getByRole('button', { name: /已执行 · 待关联/ }).click()
    await page.locator('#review-pending-link-note').fill('港股，记账未开放')
    await page.getByRole('button', { name: '保存复核结果', exact: true }).click()
    await page.getByText('待关联说明：港股，记账未开放').waitFor()
    if (priceEvidenceEnabled) {
        await page.getByText('依据第 1 版（当前第 2 版，此后的修订未参与判定）').waitFor()
    }
    await assertLayoutAndTokenColor(page, detailHeading)

    // 3. Weekly page: quick-complete denied with reason -> overdue archive -> full save & replace improvement
    await page.goto('https://journal.invalid/decisions/weekly')
    const weeklyHeading = page.getByRole('heading', { name: '每周纪律检查', exact: true })
    await weeklyHeading.waitFor()
    await assertLayoutAndTokenColor(page, weeklyHeading)

    await page.getByRole('button', { name: '零成交一键完成', exact: true }).click()
    await page.getByText(/当前不满足零成交一键完成条件/).waitFor()

    await page.getByRole('button', { name: '一键归档过期未复核', exact: true }).click()
    await page.getByText(/已一键归档 1 条过期未复核冲动/).waitFor()

    await page.locator('#weekly-went-well').fill('忍住了暴涨追高')
    await page.locator('#weekly-recurring-issue').fill('盘中容易看分时图')
    await page.getByRole('button', { name: /替换为新改进项/ }).click()
    await page.locator('#weekly-new-improvement-text').fill('暴涨超过 5% 当天不追买，先冷静 24 小时')
    await page.getByRole('button', { name: '保存本周周检', exact: true }).click()
    await page.getByText(/本周周检已保存/).waitFor()
    await page.getByText('暴涨超过 5% 当天不追买，先冷静 24 小时').first().waitFor()
    await page.getByText('未周检', { exact: true }).first().waitFor()
    await assertLayoutAndTokenColor(page, weeklyHeading)

    assert.deepEqual(errors, [])
    console.log(
        `${width}x${height} priceEvidence=${priceEvidenceEnabled} OK: full PJ-006 SPA decision flow verified`,
    )
    await page.close()
}

;(async () => {
    const openApiValidator = await import(validatorModuleUrl)
    const browser = await chromium.launch()
    try {
        await runFlow(browser, { width: 1366, height: 768, priceEvidenceEnabled: false }, openApiValidator)
        await runFlow(browser, { width: 390, height: 844, priceEvidenceEnabled: false }, openApiValidator)
        await runFlow(browser, { width: 1366, height: 768, priceEvidenceEnabled: true }, openApiValidator)
        await runFlow(browser, { width: 390, height: 844, priceEvidenceEnabled: true }, openApiValidator)
    } finally {
        await browser.close()
    }
})()
