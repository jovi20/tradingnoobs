import { expect, test, type Page } from '@playwright/test'
import type { AccountValuation, ValuationAccount } from '../lib/api/account-valuations'
import { guardOpenApiWriteRequest } from './openapi-mock-guard'

async function install(page: Page, empty = false, failAfterSave = false) {
    const accounts: ValuationAccount[] = empty ? [] : ['IBKR', 'Binance', 'Kraken'].map(name => ({ public_id: name.toLowerCase(), name, broker: name, latest: null, stale: false }))
    const rows: AccountValuation[] = []
    const requests: { key: string | undefined; body: Record<string, string> }[] = []
    const replays = new Map<string, AccountValuation>()
    let failOnce = failAfterSave
    if (accounts.length) {
        for (const [index, currency] of ['HKD', 'USDT'].entries()) {
            const row = { public_id: `seed-${index}`, account_public_id: accounts[index + 1].public_id, amount: index ? '0.00000000' : '8000.00000000', currency, as_of: '2026-01-01T00:00:00Z', source: 'MANUAL', note: '', revision_of: null, revision_reason: '', superseded_by: null, recorded_at: '2026-01-01T00:00:00Z' } as AccountValuation
            rows.push(row); accounts[index + 1].latest = row; accounts[index + 1].stale = true
        }
    }
    await page.addInitScript(() => localStorage.setItem('tradingnoobs_token', 'browser-test-token'))
    await page.route('**/api/**', async route => {
        const url = new URL(route.request().url())
        const path = url.pathname
        if (!(await guardOpenApiWriteRequest(route, url))) return
        const reply = (body: unknown, status = 200) => route.fulfill({ status, contentType: 'application/json', body: JSON.stringify(body) })
        if (path === '/api/auth/me') return reply({ id: 1, public_id: 'user', email: 'test@example.com', role: 'user', timezone: 'Asia/Shanghai', status: 'ACTIVE', is_active: true })
        if (path === '/api/settings') return reply({ id: 1, user_id: 1, theme: 'light' })
        if (path === '/api/account-valuations' && route.request().method() === 'GET') return reply({
            generated_at: new Date().toISOString(), stale_after_days: 7, accounts,
            subtotals: accounts.flatMap(account => account.latest ? [{ currency: account.latest.currency, amount: account.latest.amount, account_count: 1, oldest_as_of: account.latest.as_of, newest_as_of: account.latest.as_of }] : []),
            missing_account_count: accounts.filter(a => !a.latest).length, stale_account_count: accounts.filter(a => a.stale).length,
        })
        if (path === '/api/account-valuations/export') return reply({ format: 'account-valuations.v1', snapshots: rows, snapshot_count: rows.length, accounts, sha256: 'mock-export-checksum' })
        if (path.startsWith('/api/account-valuations/accounts/') && route.request().method() === 'GET') return reply(rows.filter(row => row.account_public_id === path.split('/').at(-1)))
        if (path.startsWith('/api/account-valuations/') && route.request().method() === 'POST') {
            const body = route.request().postDataJSON()
            const key = route.request().headers()['idempotency-key']
            requests.push({ key, body })
            if (replays.has(key)) return reply(replays.get(key), 201)
            const original = path.endsWith('/revisions') ? rows.find(row => row.public_id === path.split('/').at(-2)) : undefined
            const account = accounts.find(a => a.public_id === (original?.account_public_id ?? path.split('/').at(-1)))!
            const row: AccountValuation = { public_id: `saved-${rows.length}`, account_public_id: account.public_id, amount: body.amount, currency: body.currency, as_of: new Date(`${body.as_of}+08:00`).toISOString(), note: body.note, source: 'MANUAL', revision_of: original?.public_id ?? null, revision_reason: body.reason ?? '', superseded_by: null, recorded_at: new Date().toISOString() }
            if (original) original.superseded_by = row.public_id
            rows.push(row); account.latest = row; account.stale = false; replays.set(key, row)
            if (failOnce) { failOnce = false; return reply({ detail: '保存响应中断，请重试' }, 503) }
            return reply(row, 201)
        }
        return reply({ detail: `Unexpected request: ${path}` }, 404)
    })
    return { rows, requests }
}

async function assertLayout(page: Page) {
    expect(await page.evaluate(() => document.documentElement.scrollWidth <= window.innerWidth)).toBe(true)
    const style = await page.getByRole('heading', { name: '账户资产', exact: true }).evaluate(element => ({ color: getComputedStyle(element).color, token: getComputedStyle(document.documentElement).getPropertyValue('--tn-ink').trim() }))
    expect(style.color.replace(/[,\s]/g, '')).toBe(`rgb(${style.token.replace(/\s/g, '')})`)
}

test('record, reload, revise and export account snapshots without mixing currencies', async ({ page }, testInfo) => {
    const { rows, requests } = await install(page)
    await page.goto('/assets')
    await expect(page.getByText('已记录 2 / 3 个启用账户')).toBeVisible()
    await expect(page.getByText('1 个账户尚未记录；2 个账户超过 7 天未更新。小计只包含已记录的最新快照。')).toBeVisible()
    const ibkr = page.getByRole('article', { name: 'IBKR 账户' })
    await ibkr.getByRole('button', { name: '记录净资产' }).click()
    const form = page.getByRole('form', { name: '记录净资产', exact: true })
    await form.getByLabel('净资产金额').fill('12345.12345678')
    await form.getByLabel('估值说明（选填）').fill('IBKR Net Liquidation')
    await assertLayout(page)
    await form.getByRole('button', { name: '保存快照' }).click()
    await expect(page.getByRole('status').filter({ hasText: '快照已保存' })).toBeVisible()
    await expect(ibkr.getByText('12,345.12345678')).toBeVisible()
    expect(requests[0].body.amount).toBe('12345.12345678')
    await page.reload()
    await expect(page.getByText('已记录 3 / 3 个启用账户')).toBeVisible()
    await expect(page.getByRole('region', { name: '已记录资产小计' }).getByText(/USD · 覆盖 1 个账户/)).toBeVisible()
    await ibkr.getByRole('button', { name: '历史与修订' }).click()
    await ibkr.getByRole('button', { name: '修订这条快照' }).click()
    const revision = page.getByRole('form', { name: '修订快照', exact: true })
    await revision.getByLabel('净资产金额').fill('-10.25')
    await revision.getByLabel('修订原因').fill('抄录金额修正')
    await revision.getByRole('button', { name: '保存快照' }).click()
    await expect(ibkr.getByText('已被修订', { exact: false })).toBeVisible()
    await expect(ibkr.getByText('修订原因：抄录金额修正')).toBeVisible()
    expect(rows.find(row => row.public_id === rows.at(-1)?.revision_of)?.amount).toBe('12345.12345678')
    const downloaded = page.waitForEvent('download')
    await page.getByRole('button', { name: '导出快照' }).click()
    const download = await downloaded
    const stream = await download.createReadStream()
    let contents = ''; for await (const chunk of stream!) contents += chunk.toString()
    const exported = JSON.parse(contents)
    expect(exported.snapshot_count).toBe(4)
    expect(exported.snapshots.at(-1).amount).toBe('-10.25')
    await assertLayout(page)
    await page.screenshot({ path: testInfo.outputPath('assets.png'), fullPage: true })
})

test('retry after an uncertain save keeps the idempotency key and user input', async ({ page }) => {
    const { rows, requests } = await install(page, false, true)
    await page.goto('/assets')
    await page.getByRole('article', { name: 'IBKR 账户' }).getByRole('button', { name: '记录净资产' }).click()
    const form = page.getByRole('form', { name: '记录净资产', exact: true })
    await form.getByLabel('净资产金额').fill('0')
    await form.getByRole('button', { name: '保存快照' }).click()
    await expect(page.getByText('保存响应中断，请重试')).toBeVisible()
    await expect(form.getByLabel('净资产金额')).toHaveValue('0')
    await form.getByRole('button', { name: '保存快照' }).click()
    await expect(page.getByText('快照已保存。')).toBeVisible()
    expect(requests[0].key).toBeTruthy()
    expect(requests[0].key).toBe(requests[1].key)
    expect(rows.filter(row => row.account_public_id === 'ibkr')).toHaveLength(1)
})

test('empty account state provides a settings entry without a false total', async ({ page }) => {
    await install(page, true)
    await page.goto('/assets')
    await expect(page.getByText('先添加你的交易账户')).toBeVisible()
    await expect(page.getByRole('link', { name: '管理账户' })).toHaveAttribute('href', '/settings')
    await expect(page.getByText('已记录 0 / 0 个启用账户')).toBeVisible()
    await expect(page.getByText('0.00', { exact: true })).toHaveCount(0)
    await assertLayout(page)
})
