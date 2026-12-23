import { expect, test, type Page, type Route } from '@playwright/test'

import type { LifecycleDetailResponse } from '../lib/read-models'
import { guardOpenApiWriteRequest } from './openapi-mock-guard'

const user = {
    id: 1,
    public_id: 'user-public-id',
    email: 'journal@example.com',
    status: 'ACTIVE',
    is_active: true,
    role: 'user',
    timezone: 'Asia/Shanghai',
    created_at: '2026-07-17T00:00:00Z',
}

const account = {
    id: 7,
    public_id: 'account-public-id',
    user_id: 1,
    name: 'IBKR Journal',
    broker: 'IBKR',
    currency: 'USD',
    initial_balance: 0,
    journal_balance: 0,
    is_active: true,
    created_at: '2026-07-17T00:00:00Z',
}

const existingPosition = {
    id: 11,
    public_id: 'position-public-id',
    truth_position_public_id: 'truth-position-public-id',
    user_id: 1,
    account_id: account.id,
    symbol: 'BTC/USD',
    exchange: 'COINBASE',
    asset_type: 'CRYPTO',
    direction: 'LONG',
    status: 'OPEN',
    total_quantity: 2,
    average_entry_price: 65000,
    realized_pnl: 0,
    opened_at: '2026-07-17T00:00:00Z',
    created_at: '2026-07-17T00:00:00Z',
    screenshots: [],
    lessons: [],
    batches: [],
    asset_metadata: {
        symbol: 'BTC/USD',
        name: 'BTC/USD',
        core_type: 'CRYPTO',
        market: 'CRYPTO',
        currency: 'USD',
        sector: null,
        instrument: 'SPOT',
    },
}

const lifecycleResponse = {
    data: {
        review_status: 'OPEN',
        position_summary: {
            public_id: existingPosition.truth_position_public_id,
            route_public_id: existingPosition.public_id,
            title: existingPosition.symbol,
            status: 'OPEN',
            side: 'LONG',
            account: {
                public_id: account.public_id,
                label: account.name,
            },
            asset: {
                symbol: existingPosition.symbol,
                asset_label: existingPosition.symbol,
                instrument_label: 'CRYPTO / SPOT / COINBASE',
            },
            opened_at: existingPosition.opened_at,
            realized_pnl_gross: 0,
            realized_pnl_net: 0,
            total_fees: 0,
            quantity_opened: 2.5,
            quantity_closed: 0,
            open_quantity: 2.5,
            average_open_price: 65200,
            base_currency: 'USD',
            pnl_basis: {
                cost_basis_method: 'FIFO',
                realized_definition: 'Realized gross PnL less allocated fees',
                unrealized_definition: 'Unavailable without market data',
                fee_treatment: 'Included in realized net PnL',
                fx_treatment: 'Account currency only',
            },
        },
        thesis_block: {
            source_event_public_id: 'event-open-public-id',
            thesis: 'Add only through the canonical lifecycle.',
            invalidation_rule: 'Exit if the setup is invalidated.',
            planned_exit_rule: 'Review after the next lifecycle event.',
            sizing_rationale: 'Manual journal entry.',
            checklist_snapshot: [],
        },
        lifecycle_thread: {
            nodes: [
                {
                    node_public_id: 'event-open-public-id',
                    node_type: 'OPEN',
                    occurred_at: existingPosition.opened_at,
                    title: 'Initial open',
                    summary: 'Opened 2 BTC/USD.',
                    quantities: { quantity: 2, price: 65000, currency: 'USD' },
                },
                {
                    node_public_id: 'event-add-public-id',
                    node_type: 'ADD',
                    occurred_at: '2026-07-17T01:00:00Z',
                    title: 'Canonical ADD recorded',
                    summary: 'Added 0.5 BTC/USD through the truth event route.',
                    quantities: { quantity: 0.5, price: 66000, currency: 'USD' },
                },
            ],
        },
        result_summary: {
            headline: 'Canonical ADD recorded',
            summary: 'The position detail is rendered from the canonical lifecycle after the ADD.',
            key_numbers: [
                { label: 'Open quantity', value: '2.5' },
                { label: 'Average price', value: '$65,200' },
                { label: 'Realized PnL', value: '$0' },
            ],
        },
        execution_quality: {
            execution_quality: 'GOOD',
            checklist_miss_count: 0,
        },
        emotion_path: { points: [] },
        ledger_summary: {
            account_currency: 'USD',
            cash_effects: [],
            total_fees: 0,
            total_dividends: 0,
            total_adjustments: 0,
        },
        evidence_list: { items: [] },
        ai_sidecar: { items: [] },
    },
    meta: {
        as_of: '2026-07-17T01:00:00Z',
        generated_at: '2026-07-17T01:00:00Z',
        freshness: 'FRESH',
        source: 'MANUAL',
        maturity: 'EARLY_SIGNAL',
        value_status: 'FINAL',
    },
} satisfies LifecycleDetailResponse

type ApiHandler = (route: Route, url: URL) => Promise<boolean>

async function fulfillJson(route: Route, body: unknown, status = 200) {
    await route.fulfill({
        status,
        contentType: 'application/json',
        body: JSON.stringify(body),
    })
}

async function installApi(page: Page, handler: ApiHandler) {
    const unexpectedRequests: string[] = []
    await page.addInitScript(() => {
        window.localStorage.setItem('tradingnoobs_token', 'browser-test-token')
    })
    await page.route('**/api/**', async route => {
        const url = new URL(route.request().url())
        if (!(await guardOpenApiWriteRequest(route, url))) return
        if (await handler(route, url)) return
        if (url.pathname === '/api/auth/me') {
            await fulfillJson(route, user)
            return
        }
        if (url.pathname === '/api/settings') {
            await fulfillJson(route, { id: 1, user_id: 1, theme: 'system' })
            return
        }
        if (url.pathname === '/api/accounts') {
            await fulfillJson(route, [account])
            return
        }
        if (url.pathname === '/api/strategies') {
            await fulfillJson(route, [])
            return
        }
        if (
            route.request().method() === 'GET'
            && url.pathname === `/api/trading-positions/${existingPosition.public_id}/lifecycle`
        ) {
            await fulfillJson(route, { detail: 'Trading position not found' }, 404)
            return
        }
        if (
            route.request().method() === 'GET'
            && url.pathname === `/api/positions/${existingPosition.public_id}`
        ) {
            await fulfillJson(route, existingPosition)
            return
        }
        if (
            route.request().method() === 'GET'
            && url.pathname === `/api/positions/${existingPosition.public_id}/truth-lifecycle`
        ) {
            await fulfillJson(route, lifecycleResponse)
            return
        }
        if (
            route.request().method() === 'GET'
            && url.pathname === `/api/research/positions/${lifecycleResponse.data.position_summary.public_id}/links`
        ) {
            await fulfillJson(route, [])
            return
        }
        unexpectedRequests.push(`${route.request().method()} ${url.pathname}`)
        await fulfillJson(route, { detail: 'Unexpected test API request' }, 500)
    })
    return unexpectedRequests
}

async function choose(page: Page, label: string, option: RegExp) {
    await page.getByRole('button', { name: label, exact: true }).click()
    await page.getByRole('option', { name: option }).click()
}

async function fillTradeFields(page: Page, symbol: string) {
    await page.getByRole('textbox', { name: '标的代码' }).fill(symbol)
    await page.getByRole('textbox', { name: '交易所代码' }).fill(' coinbase ')
    await choose(page, '核心类型', /加密资产/)
    await choose(page, '市场', /加密市场/)
    await page.getByRole('spinbutton', { name: '入场价格' }).fill('66000')
    await page.getByRole('spinbutton', { name: /^数量/ }).fill('0.5')
}

async function expectNoHorizontalOverflow(page: Page) {
    const dimensions = await page.evaluate(() => ({
        scrollWidth: document.documentElement.scrollWidth,
        clientWidth: document.documentElement.clientWidth,
    }))
    expect(dimensions.scrollWidth).toBeLessThanOrEqual(dimensions.clientWidth)
}

test('complete identity preserves hedge-by-direction and ADD writes truth only', async ({ page }) => {
    const checkRequests: URL[] = []
    const truthWrites: unknown[] = []
    const legacyBatchWrites: string[] = []

    const unexpectedRequests = await installApi(page, async (route, url) => {
        if (url.pathname === '/api/positions/check/open') {
            checkRequests.push(url)
            await fulfillJson(
                route,
                url.searchParams.get('direction') === 'LONG' ? existingPosition : null,
            )
            return true
        }
        if (
            route.request().method() === 'POST'
            && url.pathname === `/api/trading-positions/${existingPosition.truth_position_public_id}/events`
        ) {
            truthWrites.push(route.request().postDataJSON())
            await fulfillJson(route, lifecycleResponse, 201)
            return true
        }
        if (url.pathname.includes('/batches') && route.request().method() !== 'GET') {
            legacyBatchWrites.push(`${route.request().method()} ${url.pathname}`)
            await fulfillJson(route, {}, 500)
            return true
        }
        return false
    })

    await page.goto('/positions/import')
    await expect(page.getByRole('heading', { name: '导入交易预览' })).toBeVisible()
    await expect(page.getByText('没有可用于首次导入的空账户')).toBeVisible()

    await page.goto('/positions/new')
    await expect(page.getByRole('heading', { name: '新增交易' })).toBeVisible()
    await expect(page.getByRole('group', { name: '方向' })).toBeVisible()
    await expect(page.getByRole('button', { name: '做多' })).toHaveAttribute('aria-pressed', 'true')
    await fillTradeFields(page, ' btc/usd ')

    await expect.poll(() => checkRequests.length).toBeGreaterThan(0)
    const firstCheck = checkRequests.at(-1)!
    expect(firstCheck.pathname).toBe('/api/positions/check/open')
    expect(firstCheck.searchParams.get('account_id')).toBe(String(account.id))
    expect(firstCheck.searchParams.get('symbol')).toBe('BTC/USD')
    expect(firstCheck.searchParams.get('exchange_code')).toBe('COINBASE')
    expect(firstCheck.searchParams.get('asset_type')).toBe('CRYPTO')
    expect(firstCheck.searchParams.get('market')).toBe('CRYPTO')
    expect(firstCheck.searchParams.get('instrument_type')).toBe('SPOT')
    expect(firstCheck.searchParams.get('quote_currency')).toBe('USD')
    await expect(page.getByText('检测到已有 BTC/USD 持仓')).toBeVisible()
    await expect(page.getByRole('button', { name: '创建交易' })).toBeDisabled()

    const beforeShort = checkRequests.length
    await page.getByRole('button', { name: '做空' }).focus()
    await page.keyboard.press('Enter')
    await expect.poll(() => checkRequests.length).toBeGreaterThan(beforeShort)
    await expect(page.getByRole('button', { name: '做空' })).toHaveAttribute('aria-pressed', 'true')
    await expect(page.getByRole('button', { name: '做多' })).toHaveAttribute('aria-pressed', 'false')
    await expect(page.getByText('检测到已有 BTC/USD 持仓')).toBeHidden()
    await expect(page.getByRole('button', { name: '创建交易' })).toBeEnabled()

    const beforeLong = checkRequests.length
    await page.getByRole('button', { name: '做多' }).focus()
    await page.keyboard.press('Space')
    await expect.poll(() => checkRequests.length).toBeGreaterThan(beforeLong)
    await expect(page.getByRole('button', { name: '做多' })).toHaveAttribute('aria-pressed', 'true')
    await expect(page.getByText('检测到已有 BTC/USD 持仓')).toBeVisible()

    const beforeAdd = checkRequests.length
    await page.getByRole('button', { name: '加仓到此仓位' }).click()
    await expect.poll(() => checkRequests.length).toBeGreaterThan(beforeAdd)
    await expect.poll(() => truthWrites.length).toBe(1)
    await expect(page).toHaveURL(`/positions/${existingPosition.public_id}`)
    await expect(page.getByRole('heading', { name: existingPosition.symbol, exact: true })).toBeVisible()
    await expect(page.getByRole('heading', { name: 'Canonical ADD recorded', exact: true })).toBeVisible()
    await expect(page.getByText('Unexpected test API request', { exact: true })).toHaveCount(0)
    expect(truthWrites[0]).toMatchObject({
        event_type: 'ADD',
        quantity: 0.5,
        price: 66000,
        currency: 'USD',
    })
    expect(truthWrites).toHaveLength(1)
    expect(legacyBatchWrites).toEqual([])
    expect(unexpectedRequests).toEqual([])
    await expectNoHorizontalOverflow(page)
})

test('non-ASCII is rejected and a duplicate-OPEN race recovers into ADD', async ({ page }) => {
    const checkRequests: URL[] = []
    const createBodies: unknown[] = []
    const truthWrites: unknown[] = []
    const legacyBatchWrites: string[] = []
    let duplicateWon = false

    const unexpectedRequests = await installApi(page, async (route, url) => {
        if (url.pathname === '/api/positions/check/open') {
            checkRequests.push(url)
            await fulfillJson(route, duplicateWon ? existingPosition : null)
            return true
        }
        if (url.pathname === '/api/positions' && route.request().method() === 'POST') {
            createBodies.push(route.request().postDataJSON())
            duplicateWon = true
            await fulfillJson(route, {
                detail: {
                    code: 'OPEN_POSITION_EXISTS',
                    message: 'Use ADD for an existing same-side lifecycle',
                    position_public_id: existingPosition.public_id,
                },
            }, 409)
            return true
        }
        if (
            route.request().method() === 'POST'
            && url.pathname === `/api/trading-positions/${existingPosition.truth_position_public_id}/events`
        ) {
            truthWrites.push(route.request().postDataJSON())
            await fulfillJson(route, lifecycleResponse, 201)
            return true
        }
        if (url.pathname.includes('/batches') && route.request().method() !== 'GET') {
            legacyBatchWrites.push(`${route.request().method()} ${url.pathname}`)
            await fulfillJson(route, {}, 500)
            return true
        }
        return false
    })

    await page.goto('/positions/new')
    await expect(page.getByRole('heading', { name: '新增交易' })).toBeVisible()
    await fillTradeFields(page, '\u00a0btc/usd')
    await page.getByRole('button', { name: '创建交易' }).click()
    await expect(page.getByText('标的代码仅支持 ASCII 字符')).toBeVisible()
    expect(createBodies).toEqual([])
    expect(checkRequests).toEqual([])

    await page.getByRole('textbox', { name: '标的代码' }).fill(' btc/usd ')
    await page.getByLabel('本笔手续费').fill('1.0025')
    await expect.poll(() => checkRequests.length).toBeGreaterThan(0)
    await page.getByRole('button', { name: '创建交易' }).click()

    await expect.poll(() => createBodies.length).toBe(1)
    expect(createBodies[0]).toMatchObject({
        fee_amount: '1.0025',
        fee_currency: 'USD',
        account_id: account.id,
        symbol: 'BTC/USD',
        exchange_code: 'COINBASE',
        asset_type: 'CRYPTO',
        direction: 'LONG',
        asset_metadata: {
            core_type: 'CRYPTO',
            market: 'CRYPTO',
            currency: 'USD',
            instrument: 'SPOT',
        },
    })
    await expect(page.getByText('检测到已有 BTC/USD 持仓')).toBeVisible()
    await expect(page.getByRole('button', { name: '加仓到此仓位' })).toBeVisible()
    await expect(page.getByText('[object Object]')).toHaveCount(0)
    await page.getByRole('button', { name: '加仓到此仓位' }).focus()
    await page.keyboard.press('Enter')
    await expect.poll(() => truthWrites.length).toBe(1)
    await expect(page).toHaveURL(`/positions/${existingPosition.public_id}`)
    await expect(page.getByRole('heading', { name: existingPosition.symbol, exact: true })).toBeVisible()
    await expect(page.getByRole('heading', { name: 'Canonical ADD recorded', exact: true })).toBeVisible()
    await expect(page.getByText('Unexpected test API request', { exact: true })).toHaveCount(0)
    expect(truthWrites[0]).toMatchObject({
        event_type: 'ADD',
        fee_amount: '1.0025',
        fee_currency: 'USD',
        quantity: 0.5,
        price: 66000,
        currency: 'USD',
    })
    expect(truthWrites).toHaveLength(1)
    expect(legacyBatchWrites).toEqual([])
    expect(unexpectedRequests).toEqual([])
    await expectNoHorizontalOverflow(page)
})

test.describe('trade time with a UTC device and Shanghai profile', () => {
    test.use({ timezoneId: 'UTC' })

    for (const edit of [false, true]) {
        test(edit ? 'OPEN uses the edited profile minute' : 'OPEN preserves the exact instant on confirmation', async ({ page }) => {
            const instant = '2026-07-17T16:15:37.456Z'
            await page.clock.setFixedTime(new Date(instant))
            const writes: Record<string, unknown>[] = []
            await installApi(page, async (route, url) => {
                if (url.pathname === '/api/positions/check/open') {
                    await fulfillJson(route, null)
                    return true
                }
                if (url.pathname !== '/api/positions' || route.request().method() !== 'POST') return false
                writes.push(route.request().postDataJSON())
                await fulfillJson(route, existingPosition, 201)
                return true
            })
            await page.goto('/positions/new')
            await fillTradeFields(page, 'BTC/USD')
            const trigger = page.getByRole('button', { name: /入场时间.*Asia\/Shanghai/ })
            await expect(trigger).toContainText('2026-07-18 00:15')
            await trigger.click()
            const dialog = page.getByRole('dialog', { name: '选择日期和时间' })
            const time = dialog.getByLabel('时间', { exact: true })
            await expect(time).toHaveValue('00:15')
            await time.fill('12:34')
            await dialog.getByText('取消', { exact: true }).click()
            await trigger.click()
            await expect(time).toHaveValue('00:15')
            if (edit) {
                await dialog.getByRole('button', { name: /2026年7月17日/ }).click()
                await time.fill('09:30')
            }
            await dialog.getByText('确认', { exact: true }).click()
            if (edit) await expect(trigger).toContainText('2026-07-17 09:30')
            await page.getByRole('button', { name: '创建交易', exact: true }).click()
            await expect.poll(() => writes.length).toBe(1)
            expect(writes[0].entry_time).toBe(edit ? '2026-07-17T09:30' : instant)
        })
    }
    for (const [type, quantity] of [['ADD', '1'], ['REDUCE', '1'], ['CLOSE', '2.5']]) {
        test(type + ' submits the selected trade time', async ({ page }) => {
            const instant = '2026-07-17T01:15:37.456Z'
            await page.clock.setFixedTime(new Date(instant))
            const writes: unknown[] = []
            await installApi(page, async (route, url) => {
                if (url.pathname !== `/api/trading-positions/${existingPosition.truth_position_public_id}/events`) return false
                writes.push(route.request().postDataJSON())
                await fulfillJson(route, lifecycleResponse, 201)
                return true
            })
            const path = `/positions/${existingPosition.public_id}/add-batch`
            await page.goto(path + (type === 'ADD' ? '' : '?type=EXIT'))
            await page.getByRole('button', { name: /2026-07-17 09:15 Asia\/Shanghai/ }).click()
            const picker = page.getByRole('dialog', { name: '选择日期和时间' })
            if (type === 'ADD') await picker.getByLabel('时间', { exact: true }).fill('09:45')
            await picker.getByText('确认', { exact: true }).click()
            const fields = page.getByRole('spinbutton')
            await fields.nth(0).fill('120')
            await fields.nth(1).fill(quantity)
            await page.getByRole('button', { name: /^确认(加仓|减仓|平仓)$/ }).click()
            await expect.poll(() => writes.length).toBe(1)
            expect(writes[0]).toMatchObject({
                event_type: type,
                occurred_at: type === 'ADD' ? '2026-07-17T09:45' : instant,
            })
        })
    }
})

for (const [eventType, quantity, action] of [['ADD', '1', '加仓'], ['REDUCE', '1', '减仓'], ['CLOSE', '2.5', '平仓']]) {
    test(`manual ${eventType} validates and posts the fee for the entire fill`, async ({ page }) => {
        const writes: unknown[] = []
        const unexpected = await installApi(page, async (route, url) => {
            if (url.pathname !== `/api/trading-positions/${existingPosition.truth_position_public_id}/events`) return false
            writes.push(route.request().postDataJSON())
            await fulfillJson(route, lifecycleResponse, 201)
            return true
        })
        const path = `/positions/${existingPosition.public_id}`
        await page.goto(path + '/add-batch' + (eventType === 'ADD' ? '' : '?type=EXIT'))
        await page.getByLabel(/^价格/).fill('120')
        await page.getByLabel(/^数量/).fill(quantity)
        const fee = page.getByLabel('本笔手续费')
        const submit = page.getByRole('button', { name: '确认' + action, exact: true })
        await fee.fill('-1')
        await submit.click()
        await expect(page.getByText(/手续费须为非负金额/)).toBeVisible()
        expect(writes).toHaveLength(0)
        await fee.fill('0.12345678')
        await expectNoHorizontalOverflow(page)
        await submit.click()
        await expect(page).toHaveURL(path)
        expect(writes).toHaveLength(1)
        expect(writes[0]).toMatchObject({ event_type: eventType, fee_amount: '0.12345678', fee_currency: 'USD' })
        expect(unexpected).toEqual([])
    })
}

for (const includeOptional of [false, true]) {
    test(`quick entry submits with optional section ${includeOptional ? 'filled then folded' : 'untouched'}`, async ({ page }) => {
        const writes: Record<string, unknown>[] = []
        const unexpected = await installApi(page, async (route, url) => {
            if (url.pathname === '/api/positions/check/open') {
                await fulfillJson(route, null)
                return true
            }
            if (url.pathname === '/api/positions' && route.request().method() === 'POST') {
                writes.push(route.request().postDataJSON())
                await fulfillJson(route, existingPosition, 201)
                return true
            }
            return false
        })
        await page.goto('/positions/new')
        await expect(page.getByText('先记下成交，理由和复盘可以稍后补充。')).toBeVisible()
        await fillTradeFields(page, 'BTC/USD')
        await expect(page.getByLabel('本笔手续费')).toHaveAccessibleDescription(/价格已含手续费时请留空/)
        await expect(page.getByLabel('计划入场价', { exact: true })).toBeHidden()
        if (includeOptional) {
            await page.getByText('计划、策略和情绪（可选）', { exact: true }).click()
            await page.getByLabel('计划入场价', { exact: true }).fill('65000')
            await page.getByLabel('计划止损价', { exact: true }).fill('60000')
            await choose(page, '入场情绪', /平静/)
            await choose(page, '信心指数', /4 - 较高/)
            await page.getByText('计划、策略和情绪（可选）', { exact: true }).click()
            await expect(page.getByLabel('计划入场价', { exact: true })).toBeHidden()
        }
        await expectNoHorizontalOverflow(page)
        await page.getByRole('button', { name: '创建交易', exact: true }).click()
        await expect.poll(() => writes.length).toBe(1)
        await expect(page).toHaveURL(`/positions/${existingPosition.public_id}`)
        expect(writes[0]).toMatchObject({ account_id: account.id, quantity: 0.5, entry_price: 66000 })
        expect(writes[0]).not.toHaveProperty('entry_reason')
        expect(writes[0]).not.toHaveProperty('fee_amount')
        expect(writes[0]).not.toHaveProperty('fee_currency')
        if (includeOptional) {
            expect(writes[0]).toMatchObject({ planned_entry_price: 65000, planned_stop_loss: 60000, entry_emotion: 'calm', entry_confidence: 4 })
        } else {
            for (const field of ['strategy_id', 'planned_entry_price', 'planned_stop_loss', 'entry_emotion', 'entry_confidence']) {
                expect(writes[0]).not.toHaveProperty(field)
            }
        }
        expect(unexpected).toEqual([])
    })
}

for (const confidence of [undefined, 4]) {
    test(`three-question review preserves folded fields and ${confidence ?? 'missing'} confidence`, async ({ page }, testInfo) => {
        const current: LifecycleDetailResponse = structuredClone(lifecycleResponse)
        const node = current.data.lifecycle_thread.nodes[0]
        node.emotion = '冷静'
        node.note = '原有备注'
        node.confidence = confidence
        const writes: Record<string, unknown>[] = []
        const unexpected = await installApi(page, async (route, url) => {
            if (url.pathname === `/api/positions/${existingPosition.public_id}/truth-lifecycle`) {
                await fulfillJson(route, current)
                return true
            }
            if (url.pathname === `/api/trading-positions/${existingPosition.truth_position_public_id}/events/${node.node_public_id}/narrative` && route.request().method() === 'PATCH') {
                const payload = route.request().postDataJSON()
                writes.push(payload)
                node.summary = payload.reason
                node.note = payload.note
                current.data.thesis_block.invalidation_rule = payload.invalidation_rule
                current.data.thesis_block.planned_exit_rule = payload.planned_exit_rule
                await fulfillJson(route, current)
                return true
            }
            return false
        })
        await page.goto(`/positions/${existingPosition.public_id}`)
        await page.getByRole('button', { name: '补充交易理由', exact: true }).click()
        const dialog = page.getByRole('dialog', { name: '补充交易理由' })
        await expect(dialog).toBeVisible()
        await expect.poll(async () => {
            const box = await dialog.boundingBox()
            const viewport = page.viewportSize()!
            return Boolean(box && box.x >= 0 && box.y >= 0 && box.x + box.width <= viewport.width && box.y + box.height <= viewport.height)
        }).toBe(true)
        await expect(dialog.getByLabel('交易假设', { exact: true })).toBeHidden()
        await dialog.getByLabel('为什么做这笔操作？').fill('记录当时的判断')
        await dialog.getByLabel('什么情况说明判断错了？').fill('原有假设不再成立')
        await dialog.getByLabel('接下来准备怎么做？').fill('下周复盘后决定')
        // Existing optional values stay untouched even when the section is never opened.
        await expectNoHorizontalOverflow(page)
        const colors = await dialog.evaluate(el => {
            const style = getComputedStyle(el)
            return { background: style.backgroundColor, color: style.color }
        })
        expect(colors.background).not.toBe('rgba(0, 0, 0, 0)')
        expect(colors.background).not.toBe(colors.color)
        await page.screenshot({ path: testInfo.outputPath('review-three-questions.png') })
        await dialog.getByRole('button', { name: '保存理由', exact: true }).click()
        await expect(dialog).toBeHidden()
        expect(writes).toHaveLength(1)
        expect(writes[0]).toMatchObject({
            reason: '记录当时的判断', invalidation_rule: '原有假设不再成立', planned_exit_rule: '下周复盘后决定',
            thesis: lifecycleResponse.data.thesis_block.thesis, sizing_rationale: lifecycleResponse.data.thesis_block.sizing_rationale,
            emotion: '冷静', note: '原有备注',
        })
        if (confidence === undefined) expect(writes[0]).not.toHaveProperty('confidence')
        else expect(writes[0].confidence).toBe(confidence)
        for (const field of ['quantity', 'price', 'fee_amount']) expect(writes[0]).not.toHaveProperty(field)
        await page.reload()
        await page.getByRole('button', { name: '补充交易理由', exact: true }).click()
        await expect(dialog.getByLabel('为什么做这笔操作？')).toHaveValue('记录当时的判断')
        await dialog.getByText('更多细节（可选）', { exact: true }).click()
        await expect(dialog.getByLabel('补充备注', { exact: true })).toHaveValue('原有备注')
        await expect(dialog.getByLabel('信心度', { exact: true })).toHaveValue(confidence === undefined ? '' : '4')
        await page.keyboard.press('Escape')
        await expect(dialog).toBeHidden()
        expect(unexpected).toEqual([])
    })
}
