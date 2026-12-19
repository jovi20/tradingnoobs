// NODE_PATH="$PWD/frontend/node_modules" node deployment/personal/web/navigation.test.cjs /path/to/dist
const { chromium } = require('playwright')
const assert = require('node:assert/strict')
const path = require('node:path')

async function check(browser, width) {
    const page = await browser.newPage({viewport: {width, height: 844}})
    page.setDefaultTimeout(5000)
    let documents = 0, auth = 0, accessSessions = 0
    const errors = []
    page.on('pageerror', error => errors.push(error.message))
    await page.route('**/*', route => {
        const request = route.request()
        const url = new URL(request.url())
        const name = url.pathname
        if (request.resourceType() === 'document') documents++
        if (!name.startsWith('/api/')) {
            return route.fulfill({path: path.join(process.argv[2], name.startsWith('/static/') ? name : 'index.html')})
        }
        if (name.startsWith('/api/auth/')) auth++
        if (name === '/api/auth/access-session') accessSessions++
        const data = {
            '/api/auth/access-session': {access_token: 'test'},
            '/api/auth/me': {id: 1, role: 'user', email: 'user@example.invalid', timezone: 'Asia/Shanghai'},
            '/api/personal/capabilities': {DECISION_PRICE_EVIDENCE: false},
            '/api/settings': {theme: 'light'},
            '/api/account-valuations': {accounts: [], subtotals: [], missing_account_count: 0, stale_account_count: 0},
            '/api/decisions/impulses': [],
            '/api/decisions/improvements': {active: null, history: []},
            '/api/decisions/weekly/current': {
                generated_at: '2026-08-12T04:00:00Z',
                week: {
                    week_start: '2026-08-10',
                    timezone: 'Asia/Shanghai',
                    starts_at: '2026-08-09T16:00:00Z',
                    ends_at: '2026-08-16T16:00:00Z',
                },
                check: null,
                trades: [],
                pending_reasons: [],
                impulses_due: [],
                impulses_overdue: [],
                impulses_this_week: {total: 0, by_state: {}},
                finhub_checks: [],
                finhub_next_improvements: [],
                journal_entries_count: 0,
                journal_entries: [],
                open_positions: [],
                latest_snapshots: {
                    generated_at: '2026-08-12T04:00:00Z',
                    stale_after_days: 7,
                    accounts: [],
                    subtotals: [],
                    missing_account_count: 0,
                    stale_account_count: 0,
                },
                unbooked: {pending_link_count: 0, note: '港股、期权、USDT 成交尚未入账'},
                active_improvement: null,
                quick_eligible: {eligible: true, blocking_reasons: []},
            },
            '/api/decisions/weekly': [],
        }
        return route.fulfill({json: data[name] ?? []})
    })
    await page.clock.setFixedTime(new Date(2026, 7, 12, 12)) // August spans six weeks.
    await page.goto('https://journal.invalid/assets')
    const heading = name => page.getByRole('heading', {name, exact: true}).waitFor()
    await heading('账户资产')
    const shell = await page.locator('main').elementHandle()
    const initialAuth = auth
    await page.locator('a[href="/positions"]:visible').first().click()
    await heading('交易记录')
    await page.locator('a[href="/assets"]:visible').first().click()
    await heading('账户资产')
    await page.goBack()
    await heading('交易记录')
    await page.goForward()
    await heading('账户资产')
    await page.locator('a[href="/decisions"]:visible').first().click()
    await heading('先停一下，再回看决定')
    assert.equal(await shell.evaluate(node => node === document.querySelector('main')), true)
    assert.equal(documents, 1)
    assert.equal(auth, initialAuth)

    if (width < 768) {
        // Spec §7.4 & §11 Q2: mobile bottom nav replaces /daily with /decisions and keeps 5 tabs.
        assert.equal(await page.locator('nav.fixed a').count(), 5)
        assert.equal(await page.locator('nav.fixed a[href="/decisions"]').count(), 1)
        assert.equal(await page.locator('nav.fixed a[href="/daily"]').count(), 0)
        // Daily remains accessible via direct link on mobile.
        await page.goto('https://journal.invalid/daily')
    } else {
        await page.locator('a[href="/daily"]:visible').first().click()
    }
    const days = page.locator('main button[aria-pressed]')
    await days.first().waitFor()
    assert.equal(await days.count(), 42)
    const screens = width < 768 ? [[320, 568], [375, 667], [390, 844]] : [[1024, 600], [1366, 768]]
    for (const [w, h] of screens) {
        await page.setViewportSize({width: w, height: h})
        const fits = await days.last().evaluate(day => {
            const nav = document.querySelector('nav.fixed')
            const limit = nav?.getClientRects().length ? nav.getBoundingClientRect().top : innerHeight
            return day.getBoundingClientRect().bottom <= limit && document.documentElement.scrollWidth <= innerWidth
        })
        assert.ok(fits, `Calendar should fit ${w}x${h}`)
    }
    await page.getByLabel('下一个月').click()
    assert.equal(await days.count(), 35)
    await days.nth(15).click()
    assert.equal(await days.nth(15).getAttribute('aria-pressed'), 'true')
    if (width >= 768) {
        assert.equal(await shell.evaluate(node => node === document.querySelector('main')), true)
        assert.equal(documents, 1)
        assert.equal(auth, initialAuth)
    } else {
        assert.equal(documents, 2)
        assert.equal(accessSessions, 1)
    }
    assert.deepEqual(errors, [])
    console.log(width, 'OK: decisions nav, mobile /daily direct link, same shell, no repeated session login')
    await page.close()
}

;(async () => {
    const browser = await chromium.launch()
    try {
        for (const width of [1440, 390]) await check(browser, width)
    } finally {
        await browser.close()
    }
})()
