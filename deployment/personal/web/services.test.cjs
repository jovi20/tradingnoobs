// NODE_PATH="$PWD/frontend/node_modules" node deployment/personal/web/services.test.cjs /path/to/dist
const { chromium } = require('playwright')
const assert = require('node:assert/strict')
const path = require('node:path')

async function check(browser, width) {
    const page = await browser.newPage({viewport: {width, height: 844}})
    page.setDefaultTimeout(6000)
    const profiles = new Map()
    const usageEvents = []
    const otherConfig = {configured:false, enabled:false}
    const errors = []
    page.on('pageerror', error => errors.push(error.message))

    await page.route('**/*', route => {
        const request = route.request()
        const url = new URL(request.url())
        const name = url.pathname
        if (!name.startsWith('/api/')) {
            return route.fulfill({path: path.join(process.argv[2], name.startsWith('/static/') ? name : 'index.html')})
        }
        if (name === '/api/personal/services') {
            const list = [...profiles.values()]
            return route.fulfill({json: {
                ai: {configured: list.length > 0, enabled: list.some(p => p.enabled), profile_count: list.length, enabled_count: list.filter(p => p.enabled).length},
                ai_profiles: list,
                market: otherConfig, ibkr: otherConfig, binance: otherConfig, kraken: otherConfig,
            }})
        }
        if (name.startsWith('/api/personal/ai/profiles/')) {
            const parts = name.slice('/api/personal/ai/profiles/'.length).split('/')
            const pid = parts[0]
            const action = parts[1]
            if (action === 'test') {
                return route.fulfill({json: {models: pid === 'gemini' ? ['gemini-2.5-flash', 'gemini-2.5-pro'] : ['gpt-4o-mini', 'gpt-5'], message: '连接成功，模型可用'}})
            }
            if (action === 'run') {
                const p = profiles.get(pid)
                usageEvents.push({
                    created_at: '2026-12-14T13:00:00Z', profile_id: pid, label: p.label, protocol: p.protocol,
                    model: p.model, effort: p.effort, mode: 'single', outcome: 'SUCCESS', duration_ms: 820,
                    usage_reported: true, input_tokens: 50, output_tokens: 30, reasoning_tokens: 10, total_tokens: 90,
                    provider_cost_usd: null, error_kind: null,
                })
                return route.fulfill({json: {message: `${p.label} 回复`, duration_ms: 820, usage: {usage_reported: true, input_tokens: 50, output_tokens: 30, reasoning_tokens: 10, cached_input_tokens: 0, total_tokens: 90, provider_cost_usd: null, billing_basis: 'provider_tokens_only'}}})
            }
            if (request.method() === 'PUT') {
                const body = request.postDataJSON()
                const saved = {id: pid, label: body.label, configured: true, enabled: false, endpoint: body.endpoint, model: body.model, protocol: body.protocol, effort: body.effort}
                profiles.set(pid, saved)
                return route.fulfill({json: saved})
            }
            if (request.method() === 'PATCH') {
                const updated = {...profiles.get(pid), ...request.postDataJSON()}
                profiles.set(pid, updated)
                return route.fulfill({json: updated})
            }
            if (request.method() === 'DELETE') {
                profiles.delete(pid)
                return route.fulfill({json: {id: pid, configured: false, enabled: false}})
            }
        }
        if (name === '/api/personal/ai/compare') {
            const {profile_ids} = request.postDataJSON()
            const results = profile_ids.map(pid => {
                const p = profiles.get(pid)
                usageEvents.push({
                    created_at: '2026-12-14T13:01:00Z', profile_id: pid, label: p.label, protocol: p.protocol,
                    model: p.model, effort: p.effort, mode: 'compare', outcome: 'SUCCESS', duration_ms: 950,
                    usage_reported: true, input_tokens: 100, output_tokens: 80, reasoning_tokens: 20, total_tokens: 200,
                    provider_cost_usd: null, error_kind: null,
                })
                return {
                    profile_id: pid, label: p.label, model: p.model, protocol: p.protocol, effort: p.effort,
                    ok: true, message: `${p.label} 交叉评估结论`, error: null, duration_ms: 950,
                    usage: {usage_reported: true, input_tokens: 100, output_tokens: 80, reasoning_tokens: 20, cached_input_tokens: 0, total_tokens: 200, provider_cost_usd: null, billing_basis: 'provider_tokens_only'},
                }
            })
            return route.fulfill({json: {results}})
        }
        if (name === '/api/personal/ai/usage') {
            const totalTokens = usageEvents.reduce((acc, e) => acc + (e.total_tokens || 0), 0)
            const byProfile = [...profiles.values()].map(p => {
                const mine = usageEvents.filter(e => e.profile_id === p.id)
                return {
                    profile_id: p.id, label: p.label, protocol: p.protocol, model: p.model,
                    calls: mine.length, success_calls: mine.length, failed_calls: 0,
                    input_tokens: mine.reduce((a, e) => a + e.input_tokens, 0),
                    output_tokens: mine.reduce((a, e) => a + e.output_tokens, 0),
                    reasoning_tokens: mine.reduce((a, e) => a + e.reasoning_tokens, 0),
                    total_tokens: mine.reduce((a, e) => a + e.total_tokens, 0),
                    avg_duration_ms: 950, reported_cost_usd: null,
                }
            }).filter(r => r.calls > 0)
            return route.fulfill({json: {
                window_days: Number(url.searchParams.get('days') || 30), timezone: 'Asia/Shanghai', generated_at: '2026-12-14T13:01:00Z',
                summary: {
                    total_calls: usageEvents.length, success_calls: usageEvents.length, failed_calls: 0, timeout_calls: 0,
                    usage_reported_calls: usageEvents.length, missing_usage_calls: 0,
                    input_tokens: usageEvents.reduce((a, e) => a + e.input_tokens, 0),
                    output_tokens: usageEvents.reduce((a, e) => a + e.output_tokens, 0),
                    reasoning_tokens: usageEvents.reduce((a, e) => a + e.reasoning_tokens, 0),
                    cached_input_tokens: 0, total_tokens: totalTokens,
                    reported_cost_usd: null, cost_known_calls: 0, cost_unknown_calls: usageEvents.length,
                },
                by_profile: byProfile, daily: [], recent: usageEvents,
            }})
        }
        const data = {
            '/api/auth/access-session': {access_token: 'test'},
            '/api/auth/me': {id:1,role:'admin',email:'user@example.invalid',timezone:'Asia/Shanghai'},
            '/api/settings': {theme:'light'},
            '/api/personal/status': {database:'postgresql',jobs:{},backup:{scheduled:true,files:[]}},
        }
        return route.fulfill({json:data[name]??[]})
    })

    await page.goto('https://journal.invalid/settings')
    await page.getByText('服务与 API Key',{exact:true}).first().click()

    // 1. Add GPT profile
    await page.locator('[name="key"]').fill('fake-gpt-key')
    await page.getByRole('button', {name: '加密保存'}).click()
    await page.getByRole('switch', {name: '启用 GPT'}).waitFor()
    await page.getByRole('switch', {name: '启用 GPT'}).click()

    // 2. Add Gemini profile alongside GPT
    await page.getByRole('button', {name: '新增配置'}).click()
    await page.getByRole('button', {name: 'Vertex AI (AQ.)', exact: true}).click()
    assert.equal(await page.locator('[name="endpoint"]').inputValue(), 'https://aiplatform.googleapis.com/v1/publishers/google')
    await page.getByRole('button', {name: 'AI Studio (AIza)', exact: true}).click()
    assert.equal(await page.locator('[name="endpoint"]').inputValue(), 'https://generativelanguage.googleapis.com/v1beta')
    assert.equal(await page.locator('[name="model"]').inputValue(), 'gemini-3.8-flash')
    await page.locator('[name="key"]').fill('fake-gemini-key')
    await page.getByRole('button', {name: '加密保存'}).click()
    await page.getByRole('switch', {name: '启用 Gemini'}).waitFor()
    await page.getByRole('switch', {name: '启用 Gemini'}).click()

    assert.equal(profiles.size, 2)

    // 3. Cross-evaluation panel appears and runs GPT + Gemini concurrently
    await page.getByRole('heading', {name: '多模型交叉评估'}).waitFor()
    await page.getByLabel('评估问题').fill('交叉评估这笔买入')
    await page.getByRole('button', {name: /并发交叉评估/}).click()
    await page.getByText('GPT 交叉评估结论').waitFor()
    await page.getByText('Gemini 交叉评估结论').waitFor()

    // 4. Usage panel reflects the 2 cross-eval calls (400 tokens total, cost unknown)
    await page.getByRole('heading', {name: 'AI 用量统计'}).waitFor()
    await page.getByText('费用未知').waitFor()
    await page.getByText('400').first().waitFor()

    assert.equal(await page.evaluate(()=>document.documentElement.scrollWidth), width)

    for (const name of ['行情数据','IBKR','Binance','Kraken']) {
        await page.getByRole('button',{name:new RegExp(name)}).click()
        await page.locator('[name="key"]').waitFor()
    }
    await page.getByText('运行状态与备份').click()
    await page.getByText('立即备份').waitFor()
    assert.deepEqual(errors,[])
    console.log(width,'multi-profile AI + cross-eval + usage UI passed')
    await page.close()
}
;(async()=>{
    const browser=await chromium.launch()
    try { for(const w of [1440,390,320]) await check(browser,w) }
    finally { await browser.close() }
})()
