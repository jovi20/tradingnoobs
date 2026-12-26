// NODE_PATH="$PWD/frontend/node_modules" node deployment/personal/web/bootstrap.test.cjs /path/to/dist
const { chromium } = require('playwright')
const assert = require('node:assert/strict')
const path = require('node:path')

const DIST_DIR = process.argv[2]
if (!DIST_DIR) {
    throw new Error('Usage: node deployment/personal/web/bootstrap.test.cjs /path/to/dist')
}

function defaultApiPayload(pathname) {
    const data = {
        '/api/auth/access-session': { access_token: 'spa-recovered' },
        '/api/auth/me': {
            id: 1,
            public_id: 'owner-1',
            role: 'admin',
            email: 'owner@example.invalid',
            timezone: 'Asia/Shanghai',
            status: 'ACTIVE',
            is_active: true,
        },
        '/api/personal/capabilities': { DECISION_PRICE_EVIDENCE: false },
        '/api/settings': { id: 1, user_id: 1, theme: 'light' },
        '/api/decisions/impulses': [],
        '/api/decisions/improvements': { active: null, history: [] },
        '/api/decisions/weekly/current': {
            generated_at: '2026-12-19T12:00:00Z',
            week: {
                week_start: '2026-12-14',
                timezone: 'Asia/Shanghai',
                starts_at: '2026-12-13T16:00:00Z',
                ends_at: '2026-12-20T16:00:00Z',
            },
            check: null,
            trades: [],
            pending_reasons: [],
            impulses_due: [],
            impulses_overdue: [],
            impulses_this_week: { total: 0, by_state: {} },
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
            unbooked: { pending_link_count: 0, note: '港股、期权、USDT 成交尚未入账' },
            active_improvement: null,
            quick_eligible: { eligible: true, blocking_reasons: [] },
        },
        '/api/decisions/weekly': [],
    }
    return data[pathname] ?? []
}

async function createPage(browser, width = 1366) {
    const page = await browser.newPage({ viewport: { width, height: 844 } })
    page.setDefaultTimeout(6000)
    const errors = []
    page.on('pageerror', error => errors.push(error.message))
    return { page, errors }
}

async function assertNoHorizontalOverflow(page) {
    const ok = await page.evaluate(() => document.documentElement.scrollWidth <= window.innerWidth)
    assert.ok(ok, 'Page should not overflow horizontally')
}

async function testMeTransient403Recovers(browser) {
    const { page, errors } = await createPage(browser, 1366)
    await page.addInitScript(() => {
        localStorage.setItem('tradingnoobs_token', 'existing-token')
    })
    let meCalls = 0
    let accessSessionCalls = 0
    await page.route('**/*', route => {
        const pathname = new URL(route.request().url()).pathname
        if (!pathname.startsWith('/api/')) {
            return route.fulfill({
                path: path.join(DIST_DIR, pathname.startsWith('/static/') ? pathname : 'index.html'),
            })
        }
        if (pathname === '/api/auth/me') {
            meCalls++
            if (meCalls === 1) {
                return route.fulfill({ status: 403, json: { detail: 'Access required' } })
            }
        }
        if (pathname === '/api/auth/access-session') {
            accessSessionCalls++
        }
        return route.fulfill({ json: defaultApiPayload(pathname) })
    })

    await page.goto('https://journal.invalid/decisions')
    await page.getByRole('heading', { name: '先停一下，再回看决定', exact: true }).waitFor()
    assert.ok(meCalls >= 2, `Expected /api/auth/me retry after 403, got ${meCalls}`)
    assert.equal(accessSessionCalls, 0)
    assert.equal(await page.getByText('暂时无法连接私人日志').count(), 0)
    assert.deepEqual(errors, [])
    await assertNoHorizontalOverflow(page)
    await page.close()
    console.log('OK: /api/auth/me transient 403 recovers via retry without fallback')
}

async function testAccessSessionTransientStatusRecovers(browser, transientStatus) {
    const { page, errors } = await createPage(browser, 390)
    let accessSessionCalls = 0
    await page.route('**/*', route => {
        const pathname = new URL(route.request().url()).pathname
        if (!pathname.startsWith('/api/')) {
            return route.fulfill({
                path: path.join(DIST_DIR, pathname.startsWith('/static/') ? pathname : 'index.html'),
            })
        }
        if (pathname === '/api/auth/access-session') {
            accessSessionCalls++
            if (accessSessionCalls === 1) {
                return route.fulfill({
                    status: transientStatus,
                    json: { detail: transientStatus === 503 ? 'Access verification temporarily unavailable' : 'Access required' },
                })
            }
        }
        return route.fulfill({ json: defaultApiPayload(pathname) })
    })

    await page.goto('https://journal.invalid/decisions')
    await page.getByRole('heading', { name: '先停一下，再回看决定', exact: true }).waitFor()
    assert.equal(accessSessionCalls, 2)
    assert.equal(await page.getByText('暂时无法连接私人日志').count(), 0)
    assert.deepEqual(errors, [])
    await assertNoHorizontalOverflow(page)
    await page.close()
    console.log(`OK: /api/auth/access-session transient ${transientStatus} recovers via retry`)
}

async function testMe401ImmediatelyExchangesAccessSession(browser) {
    const { page, errors } = await createPage(browser, 1366)
    const expiredTok = 'expired-tok'
    await page.addInitScript((tok) => {
        localStorage.setItem('tradingnoobs_token', tok)
    }, expiredTok)
    let me401Count = 0
    let accessSessionCalls = 0
    const startTs = Date.now()
    await page.route('**/*', route => {
        const request = route.request()
        const pathname = new URL(request.url()).pathname
        if (!pathname.startsWith('/api/')) {
            return route.fulfill({
                path: path.join(DIST_DIR, pathname.startsWith('/static/') ? pathname : 'index.html'),
            })
        }
        if (pathname === '/api/auth/me') {
            const authHeader = request.headers().authorization || ''
            if (authHeader === `Bearer ${expiredTok}`) {
                me401Count++
                return route.fulfill({ status: 401, json: { detail: 'Session expired' } })
            }
        }
        if (pathname === '/api/auth/access-session') {
            accessSessionCalls++
            if (accessSessionCalls === 1) {
                return route.fulfill({ status: 503, json: { detail: 'Access verification temporarily unavailable' } })
            }
        }
        return route.fulfill({ json: defaultApiPayload(pathname) })
    })

    await page.goto('https://journal.invalid/decisions')
    await page.getByRole('heading', { name: '先停一下，再回看决定', exact: true }).waitFor()
    const elapsedMs = Date.now() - startTs
    assert.equal(me401Count, 1, '401 on /api/auth/me must not be retried')
    assert.equal(accessSessionCalls, 2)
    assert.ok(elapsedMs < 3500, `Expected immediate 401 fallback without full retry wait, took ${elapsedMs}ms`)
    assert.deepEqual(errors, [])
    await page.close()
    console.log('OK: /api/auth/me 401 immediately exchanges /api/auth/access-session without waiting')
}

async function testPersistentFailureFallbackDeepLinkAndXssSafety(browser, failStatus, width) {
    const { page, errors } = await createPage(browser, width)
    let accessSessionCalls = 0
    let shouldFail = true
    await page.route('**/*', route => {
        const pathname = new URL(route.request().url()).pathname
        if (!pathname.startsWith('/api/')) {
            return route.fulfill({
                path: path.join(DIST_DIR, pathname.startsWith('/static/') ? pathname : 'index.html'),
            })
        }
        if (pathname === '/api/auth/access-session') {
            accessSessionCalls++
            if (shouldFail) {
                return route.fulfill({
                    status: failStatus,
                    json: { detail: failStatus === 503 ? 'Access verification temporarily unavailable' : 'Access required' },
                })
            }
        }
        return route.fulfill({ json: defaultApiPayload(pathname) })
    })

    const targetPath = '/decisions?q=%22%3E%3Cimg%20src=x%20onerror=window.__xss=1%3E&tab=open#sec'
    await page.goto(`https://journal.invalid${targetPath}`)

    await page.getByText('暂时无法连接私人日志。').waitFor()
    assert.equal(accessSessionCalls, 4, `Expected 1 initial + 3 retries for persistent ${failStatus}`)

    const reconnect = page.getByRole('link', { name: '重新连接', exact: true })
    await reconnect.waitFor()
    const href = await reconnect.getAttribute('href')
    assert.equal(href, targetPath, 'Reconnect link must preserve deep link path, query, and hash')

    const logout = page.getByRole('link', { name: '重新验证邮箱', exact: true })
    assert.equal(await logout.getAttribute('href'), '/cdn-cgi/access/logout')

    // Verify no XSS execution or injected HTML elements from untrusted query/hash.
    const xssCheck = await page.evaluate(() => ({
        xssFlag: window.__xss ?? null,
        injectedImages: document.querySelectorAll('#root img').length,
        injectedScripts: document.querySelectorAll('#root script').length,
    }))
    assert.deepEqual(xssCheck, { xssFlag: null, injectedImages: 0, injectedScripts: 0 })
    await assertNoHorizontalOverflow(page)

    // Clicking reconnect reloads the same deep link and recovers once backend is healthy.
    shouldFail = false
    await reconnect.click()
    await page.getByRole('heading', { name: '先停一下，再回看决定', exact: true }).waitFor()
    const afterUrl = new URL(page.url())
    assert.equal(`${afterUrl.pathname}${afterUrl.search}${afterUrl.hash}`, targetPath)
    assert.deepEqual(errors, [])
    await page.close()
    console.log(`OK: persistent ${failStatus} (${width}px) renders safe fallback preserving deep link and recovers on reconnect`)
}

async function testLocalStorageFailureDoesNotCrashBootstrap(browser) {
    const { page, errors } = await createPage(browser, 390)
    await page.addInitScript(() => {
        const deny = () => {
            throw new DOMException('Storage blocked', 'SecurityError')
        }
        Storage.prototype.getItem = deny
        Storage.prototype.setItem = deny
    })
    let accessSessionCalls = 0
    await page.route('**/*', route => {
        const pathname = new URL(route.request().url()).pathname
        if (!pathname.startsWith('/api/')) {
            return route.fulfill({
                path: path.join(DIST_DIR, pathname.startsWith('/static/') ? pathname : 'index.html'),
            })
        }
        if (pathname === '/api/auth/access-session') {
            accessSessionCalls++
            return route.fulfill({ status: 503, json: { detail: 'Access verification temporarily unavailable' } })
        }
        return route.fulfill({ json: defaultApiPayload(pathname) })
    })

    await page.goto('https://journal.invalid/decisions')
    await page.getByText('暂时无法连接私人日志。').waitFor()
    assert.equal(accessSessionCalls, 4, 'Bootstrap must continue auth retry flow even when localStorage throws')
    assert.deepEqual(errors, [])
    await page.close()
    console.log('OK: localStorage SecurityError does not crash bootstrap retry or fallback')
}

async function testAccessSessionNetworkErrorRecovers(browser) {
    const { page, errors } = await createPage(browser, 1366)
    let accessSessionCalls = 0
    await page.route('**/*', route => {
        const pathname = new URL(route.request().url()).pathname
        if (!pathname.startsWith('/api/')) {
            return route.fulfill({
                path: path.join(DIST_DIR, pathname.startsWith('/static/') ? pathname : 'index.html'),
            })
        }
        if (pathname === '/api/auth/access-session') {
            accessSessionCalls++
            if (accessSessionCalls === 1) {
                return route.abort('failed')
            }
        }
        return route.fulfill({ json: defaultApiPayload(pathname) })
    })

    await page.goto('https://journal.invalid/decisions')
    await page.getByRole('heading', { name: '先停一下，再回看决定', exact: true }).waitFor()
    assert.equal(accessSessionCalls, 2)
    assert.equal(await page.getByText('暂时无法连接私人日志').count(), 0)
    assert.deepEqual(errors, [])
    await page.close()
    console.log('OK: /api/auth/access-session transient network error recovers via retry')
}

;(async () => {
    const browser = await chromium.launch()
    try {
        await testMeTransient403Recovers(browser)
        await testAccessSessionTransientStatusRecovers(browser, 403)
        await testAccessSessionTransientStatusRecovers(browser, 503)
        await testAccessSessionNetworkErrorRecovers(browser)
        await testMe401ImmediatelyExchangesAccessSession(browser)
        await testPersistentFailureFallbackDeepLinkAndXssSafety(browser, 403, 1366)
        await testPersistentFailureFallbackDeepLinkAndXssSafety(browser, 503, 390)
        await testLocalStorageFailureDoesNotCrashBootstrap(browser)
    } finally {
        await browser.close()
    }
})()
