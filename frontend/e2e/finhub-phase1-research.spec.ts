import { expect, test, type Page } from '@playwright/test'
import type {
    ResearchBriefDetailResponse,
    ResearchBriefSummary,
    ResearchFeedIndexResponse,
} from '../lib/api/research'
import { guardOpenApiWriteRequest } from './openapi-mock-guard'

const sampleBriefs: ResearchBriefSummary[] = [
    {
        id: '2026-12-14-morning',
        date: '2026-12-14',
        coverage_date: '2026-12-11',
        session: 'morning',
        type: 'morning',
        revision: 1,
        label: '晨报',
        title: '美股晨报｜美光重回739美元，海力士ADR溢价越过禁追线',
        summary: '周一看 MU 守住 739 美元，只观察，不追 SKHY。',
        structured: true,
        published_at: null,
        archive_path: '/brief/2026-12-14-morning',
        archive_url: 'https://finhub.101465.xyz/brief/2026-12-14-morning',
        source_path: 'brief/2026-12-14-morning.md',
        content_sha256: 'a'.repeat(64),
        call: {
            claim: '预计 MU 周一守住 739 美元，但不追 SKHY。',
            confidence: 'medium',
            confidence_label: '中',
            basis: 'MU 收 756.75，SKHY 溢价 46.65% 越过 45% 禁追线。',
            falsifier: '美东 12/14 MU 收盘低于 739 记未兑现。',
            verdict: 'pending',
            verdict_label: '待核对',
            reviewed_at: null,
            review: '',
        },
    },
    {
        id: '2026-12-10-preopen-2',
        date: '2026-12-10',
        coverage_date: '2026-12-10',
        session: 'preopen',
        type: 'preopen',
        revision: 2,
        label: '盘前',
        title: '盘前修订版｜不追高',
        summary: '同日第二份报告。',
        structured: true,
        published_at: '2026-12-10T20:49:00+08:00',
        archive_path: '/brief/2026-12-10-preopen-2',
        archive_url: 'https://finhub.101465.xyz/brief/2026-12-10-preopen-2',
        source_path: 'brief/2026-12-10-preopen-2.md',
        content_sha256: 'b'.repeat(64),
        call: {
            claim: '不追半导体高溢价。',
            confidence: 'high',
            confidence_label: '高',
            basis: '溢价偏高。',
            falsifier: '溢价回落至 28% 以下。',
            verdict: 'hit',
            verdict_label: '兑现',
            reviewed_at: '2026-12-11',
            review: '溢价维持高位，条件未触发。',
        },
    },
    {
        id: '2026-08-03-morning',
        date: '2026-08-03',
        coverage_date: '2026-08-02',
        session: 'morning',
        type: 'morning',
        revision: 1,
        label: '晨报',
        title: '历史旧文｜无结构化判断',
        summary: '迁移前的旧晨报，仅阅读。',
        structured: false,
        published_at: null,
        archive_path: '/brief/2026-08-03-morning',
        archive_url: 'https://finhub.101465.xyz/brief/2026-08-03-morning',
        source_path: 'brief/2026-08-03-morning.md',
        content_sha256: 'c'.repeat(64),
        call: null,
    },
]

const sampleDetails: Record<string, ResearchBriefDetailResponse> = {
    '2026-12-14-morning': {
        ...sampleBriefs[0],
        schema_version: 'finhub.feed.v1',
        source_system: 'FINHUB',
        source_revision: 'fcad11f',
        generated_at: '2026-12-14T11:57:00Z',
        fetched_at: '2026-12-14T11:58:00Z',
        archive_base_url: 'https://finhub.101465.xyz',
        stale: false,
        content_markdown: [
            '# 美股晨报｜美光重回739美元，海力士ADR溢价越过禁追线',
            '',
            '## 行情速览',
            '',
            '|代码|收盘价|日涨跌|',
            '|---|---:|---:|',
            '|MU|$756.75|+6.62%|',
            '|SKHY|$128.85|+3.39%|',
            '',
            '详情参考 [公告链接](https://example.com/notice)。',
        ].join('\n'),
        prev: null,
        next: {
            id: sampleBriefs[1].id,
            date: sampleBriefs[1].date,
            label: sampleBriefs[1].label,
            title: sampleBriefs[1].title,
            claim: sampleBriefs[1].call?.claim ?? null,
        },
    },
    '2026-12-10-preopen-2': {
        ...sampleBriefs[1],
        schema_version: 'finhub.feed.v1',
        source_system: 'FINHUB',
        source_revision: 'fcad11f',
        generated_at: '2026-12-14T11:57:00Z',
        fetched_at: '2026-12-14T11:58:00Z',
        archive_base_url: 'https://finhub.101465.xyz',
        stale: false,
        content_markdown: '# 盘前修订版｜不追高\n\n保持纪律。',
        prev: {
            id: sampleBriefs[0].id,
            date: sampleBriefs[0].date,
            label: sampleBriefs[0].label,
            title: sampleBriefs[0].title,
            claim: sampleBriefs[0].call?.claim ?? null,
        },
        next: null,
    },
}

async function installMocks(page: Page, unavailable = false) {
    await page.addInitScript(() => localStorage.setItem('tradingnoobs_token', 'browser-test-token'))
    await page.route('**/api/**', async (route) => {
        const url = new URL(route.request().url())
        const path = url.pathname
        if (!(await guardOpenApiWriteRequest(route, url))) return
        const reply = (body: unknown, status = 200) => route.fulfill({
            status,
            contentType: 'application/json',
            body: JSON.stringify(body),
        })

        if (path === '/api/auth/me') {
            return reply({
                id: 1,
                public_id: 'user-1',
                email: 'reader@example.com',
                role: 'user',
                timezone: 'Asia/Shanghai',
                status: 'ACTIVE',
                is_active: true,
            })
        }
        if (path === '/api/settings') {
            return reply({ id: 1, user_id: 1, theme: 'light' })
        }
        if (path === '/api/timeline/home') {
            return reply({
                data: {
                    page_state: 'ZERO',
                    summary_bar: {
                        open_positions: 0,
                        pending_reviews: 0,
                        recent_closed_count: 0,
                        realized_pnl_net: 0,
                    },
                    review_inbox: {
                        counts: { total: 0, high_priority: 0 },
                        items: [],
                    },
                    timeline: {
                        active_view: 'ALL',
                        groups: [],
                        next_cursor: null,
                    },
                    context_rail: {
                        available_filters: [],
                        empty_hint: '',
                    },
                },
                meta: {
                    as_of: '2026-12-14T11:58:00Z',
                    freshness: 'FRESH',
                    coverage: 'FULL',
                    completeness: 'COMPLETE',
                    source_refs: [],
                },
            })
        }
        if (path === '/api/research/index') {
            if (unavailable) {
                const payload: ResearchFeedIndexResponse = {
                    status: 'UNAVAILABLE',
                    source_system: 'FINHUB',
                    schema_version: null,
                    source_revision: null,
                    generated_at: null,
                    fetched_at: null,
                    archive_base_url: 'https://finhub.101465.xyz',
                    stale: false,
                    error_message: '研究源暂时不可用，已保留原站入口。',
                    counts: null,
                    latest: null,
                    briefs: [],
                }
                return reply(payload)
            }
            const session = url.searchParams.get('session')
            const verdict = url.searchParams.get('verdict')
            const limitParam = url.searchParams.get('limit')
            let filtered = sampleBriefs
            if (session) filtered = filtered.filter((item) => item.session === session)
            if (verdict) {
                filtered = verdict === 'read_only'
                    ? filtered.filter((item) => item.call === null)
                    : filtered.filter((item) => item.call?.verdict === verdict)
            }
            if (limitParam) filtered = filtered.slice(0, Number(limitParam))
            const payload: ResearchFeedIndexResponse = {
                status: 'READY',
                source_system: 'FINHUB',
                schema_version: 'finhub.feed.v1',
                source_revision: 'fcad11f',
                generated_at: '2026-12-14T11:57:00Z',
                fetched_at: '2026-12-14T11:58:00Z',
                archive_base_url: 'https://finhub.101465.xyz',
                stale: false,
                error_message: null,
                counts: {
                    total: sampleBriefs.length,
                    with_call: 2,
                    structured: 2,
                    pending_review: 1,
                    read_only: 1,
                    verdicts: { pending: 1, hit: 1 },
                },
                latest: sampleBriefs[0],
                briefs: filtered,
            }
            return reply(payload)
        }
        if (path.startsWith('/api/research/briefs/')) {
            const id = path.split('/').at(-1) ?? ''
            const detail = sampleDetails[id]
            if (!detail) return reply({ detail: 'Not found' }, 404)
            return reply(detail)
        }
        if (path === '/api/research/checks' || path === '/api/positions' || path === '/api/strategies') {
            return reply([])
        }
        return reply({ detail: `Unexpected request: ${path}` }, 404)
    })
}

async function assertNoHorizontalOverflow(page: Page) {
    const fits = await page.evaluate(() => document.documentElement.scrollWidth <= window.innerWidth)
    expect(fits).toBe(true)
}

test('timeline opens latest Finhub brief, renders markdown table, and filters archive cleanly', async ({ page }) => {
    await installMocks(page, false)
    await page.goto('/timeline')

    await expect(page.getByText('最新研究')).toBeVisible()
    await expect(page.getByText('覆盖美东 2026-12-11 周五')).toBeVisible()
    await expect(page.getByText('预计 MU 周一守住 739 美元，但不追 SKHY。')).toBeVisible()
    await assertNoHorizontalOverflow(page)

    await page.getByRole('link', { name: '读全文' }).click()
    await expect(page).toHaveURL(/\/research\/2026-12-14-morning$/)
    await expect(page.getByRole('heading', { name: '美股晨报｜美光重回739美元，海力士ADR溢价越过禁追线' })).toBeVisible()
    await expect(page.getByText('发布时间：发布时间未知（仅日期）')).toBeVisible()
    await expect(page.getByRole('cell', { name: '$756.75' })).toBeVisible()
    await assertNoHorizontalOverflow(page)

    await page.getByRole('link', { name: /全部研究/ }).click()
    await expect(page).toHaveURL(/\/research$/)
    await expect(page.getByText('第 2 版')).toBeVisible()
    await page.getByRole('button', { name: '仅阅读旧文' }).click()
    await expect(page.getByText('历史旧文｜无结构化判断')).toBeVisible()
    await expect(page.getByText('盘前修订版｜不追高')).toHaveCount(0)
    await assertNoHorizontalOverflow(page)

    const sectionTabs = page.getByRole('navigation', { name: '研究与策略切换' })
    await expect(sectionTabs.getByRole('link', { name: '研究报告' })).toHaveAttribute('aria-current', 'page')
    await sectionTabs.getByRole('link', { name: '交易策略' }).click()
    await expect(page).toHaveURL(/\/strategies$/)
    await expect(page.getByRole('heading', { name: '交易策略' })).toBeVisible()
    await expect(sectionTabs.getByRole('link', { name: '交易策略' })).toHaveAttribute('aria-current', 'page')
    await assertNoHorizontalOverflow(page)
})

test('unavailable research source never blocks timeline and provides Finhub archive fallback', async ({ page }) => {
    await installMocks(page, true)
    await page.goto('/timeline')

    await expect(page.getByText('Finhub 研究')).toBeVisible()
    await expect(page.getByRole('link', { name: '原站归档' })).toHaveAttribute('href', 'https://finhub.101465.xyz')
    await expect(page.getByText('录入第一笔交易')).toBeVisible()
    await assertNoHorizontalOverflow(page)
})
