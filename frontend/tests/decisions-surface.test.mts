import assert from 'node:assert/strict'
import { readdirSync, readFileSync, statSync } from 'node:fs'
import { dirname, resolve } from 'node:path'
import test from 'node:test'
import { fileURLToPath } from 'node:url'

import { decisionsAPI } from '../lib/api/decisions.ts'

const testDir = dirname(fileURLToPath(import.meta.url))
const frontendRoot = resolve(testDir, '..')
const repoRoot = resolve(frontendRoot, '..')

function readSource(relativePath: string): string {
    return readFileSync(resolve(frontendRoot, relativePath), 'utf8')
}

function listTsFiles(relativeDir: string): string[] {
    const absDir = resolve(frontendRoot, relativeDir)
    return readdirSync(absDir).flatMap((entry) => {
        const full = resolve(absDir, entry)
        if (statSync(full).isDirectory()) {
            return listTsFiles(`${relativeDir}/${entry}`)
        }
        return /\.(ts|tsx)$/.test(entry) ? [full] : []
    })
}

test('decisionsAPI routes write requests with Idempotency-Key and expected spec §3.2 / §6.6 paths', async () => {
    const originalFetch = globalThis.fetch
    const calls: Array<{ url: string; method: string; idempotencyKey: string | null; body: string | null }> = []

    globalThis.fetch = (async (input: string | URL | Request, init?: RequestInit) => {
        const url = typeof input === 'string' ? input : input instanceof URL ? input.toString() : input.url
        const headers = new Headers(init?.headers)
        calls.push({
            url,
            method: init?.method ?? 'GET',
            idempotencyKey: headers.get('Idempotency-Key'),
            body: typeof init?.body === 'string' ? init.body : null,
        })
        return new Response(JSON.stringify({}), {
            status: 200,
            headers: { 'Content-Type': 'application/json' },
        })
    }) as typeof fetch

    try {
        await decisionsAPI.createImpulse(
            {
                contrarian_answer: 'WOULD_NOT_BUY',
                symbol: 'NVDA',
                market: 'US',
                intended_action: 'BUY',
                trigger_type: 'SURGE_CHASE',
                cooldown_hours: 24,
            },
            'k-create',
            'tok',
        )
        await decisionsAPI.listImpulses('tok', { status: 'OPEN', symbol: 'nvda', market: 'US', limit: 10 })
        await decisionsAPI.getImpulse('imp-1', 'tok')
        await decisionsAPI.reviseImpulse('imp-1', { expected_version: 1, reason: 'fix note' }, 'k-rev', 'tok')
        await decisionsAPI.reviewImpulse('imp-1', { expected_version: 2, outcome: 'ABANDONED' }, 'k-review', 'tok')
        await decisionsAPI.withdrawImpulse('imp-1', { expected_version: 3, reason: 'dup' }, 'k-wd', 'tok')
        await decisionsAPI.archiveOverdueImpulses({ week_start: '2026-12-14' }, 'k-arch', 'tok')
        await decisionsAPI.listTradeCandidates('tok', { symbol: 'nvda', since: '2026-12-19T00:00:00Z', limit: 20 })
        await decisionsAPI.createManualPrice(
            'imp-1',
            { kind: 'PRICE_OBSERVATION', observed_date: '2026-12-19', price: '130.50', currency: 'USD', source_note: 'IBKR' },
            'k-mp',
            'tok',
        )
        await decisionsAPI.reviseManualPrice(
            'mp-1',
            { kind: 'PRICE_OBSERVATION', observed_date: '2026-12-19', price: '131.00', currency: 'USD', source_note: 'IBKR', reason: 'typo' },
            'k-mp-rev',
            'tok',
        )
        await decisionsAPI.withdrawManualPrice('mp-1', { reason: 'wrong date' }, 'k-mp-wd', 'tok')
        await decisionsAPI.getMirror('tok', { symbol: 'nvda', market: 'US' })
        await decisionsAPI.getWeeklyCurrent('tok')
        await decisionsAPI.listWeekly('tok', { limit: 12 })
        await decisionsAPI.getWeekly('wk-1', 'tok')
        await decisionsAPI.createWeekly(
            { week_start: '2026-12-14', mode: 'QUICK_NO_CHANGE', improvement: { action: 'NONE' } },
            'k-wk',
            'tok',
        )
        await decisionsAPI.reviseWeekly(
            'wk-1',
            { expected_version: 1, mode: 'FULL', improvement: { action: 'NONE' }, reason: 'add reflection' },
            'k-wk-rev',
            'tok',
        )
        await decisionsAPI.withdrawWeekly('wk-1', { expected_version: 2, reason: 'redo' }, 'k-wk-wd', 'tok')
        await decisionsAPI.restoreWeekly('wk-1', { expected_version: 3, reason: 'restore' }, 'k-wk-res', 'tok')
        await decisionsAPI.listImprovements('tok')
        await decisionsAPI.reviseImprovement('impr-1', { expected_version: 1, text: 'wait 24h', reason: 'clarify' }, 'k-impr-rev', 'tok')
        await decisionsAPI.withdrawImprovement('impr-1', { expected_version: 2, reason: 'done' }, 'k-impr-wd', 'tok')
        await decisionsAPI.exportDecisions('tok')
        await decisionsAPI.getImpulsePriceEvidence('imp-1', 'tok')
    } finally {
        globalThis.fetch = originalFetch
    }

    const expectedPaths: Array<[string, string, string | null]> = [
        ['POST', '/api/decisions/impulses', 'k-create'],
        ['GET', '/api/decisions/impulses?status=OPEN&symbol=NVDA&market=US&limit=10', null],
        ['GET', '/api/decisions/impulses/imp-1', null],
        ['POST', '/api/decisions/impulses/imp-1/revisions', 'k-rev'],
        ['POST', '/api/decisions/impulses/imp-1/reviews', 'k-review'],
        ['POST', '/api/decisions/impulses/imp-1/withdraw', 'k-wd'],
        ['POST', '/api/decisions/impulses/archive-overdue', 'k-arch'],
        ['GET', '/api/decisions/trade-candidates?symbol=NVDA&since=2026-12-19T00%3A00%3A00Z&limit=20', null],
        ['POST', '/api/decisions/impulses/imp-1/manual-prices', 'k-mp'],
        ['POST', '/api/decisions/manual-prices/mp-1/revisions', 'k-mp-rev'],
        ['POST', '/api/decisions/manual-prices/mp-1/withdraw', 'k-mp-wd'],
        ['GET', '/api/decisions/mirror?symbol=NVDA&market=US', null],
        ['GET', '/api/decisions/weekly/current', null],
        ['GET', '/api/decisions/weekly?limit=12', null],
        ['GET', '/api/decisions/weekly/wk-1', null],
        ['POST', '/api/decisions/weekly', 'k-wk'],
        ['POST', '/api/decisions/weekly/wk-1/revisions', 'k-wk-rev'],
        ['POST', '/api/decisions/weekly/wk-1/withdraw', 'k-wk-wd'],
        ['POST', '/api/decisions/weekly/wk-1/restore', 'k-wk-res'],
        ['GET', '/api/decisions/improvements', null],
        ['POST', '/api/decisions/improvements/impr-1/revisions', 'k-impr-rev'],
        ['POST', '/api/decisions/improvements/impr-1/withdraw', 'k-impr-wd'],
        ['GET', '/api/decisions/export', null],
        ['GET', '/api/decision-price-evidence/impulses/imp-1', null],
    ]

    assert.equal(calls.length, expectedPaths.length)
    for (let i = 0; i < expectedPaths.length; i += 1) {
        const [method, suffix, key] = expectedPaths[i]
        assert.equal(calls[i].method, method)
        assert.equal(calls[i].url.endsWith(suffix), true, `expected ${calls[i].url} to end with ${suffix}`)
        assert.equal(calls[i].idempotencyKey, key)
    }
})

test('PriceEvidencePanel fails closed without mounting query when DECISION_PRICE_EVIDENCE is disabled', () => {
    const source = readSource('components/decisions/PriceEvidencePanel.tsx')

    assert.match(source, /useEffectiveCapabilities\(\)/)
    assert.match(
        source,
        /if \(!isEffectiveCapabilityEnabled\(effectiveCapabilities, 'DECISION_PRICE_EVIDENCE'\)\) \{\s*return null\s*\}/,
    )
    assert.match(source, /evaluationBasisLabel\(latest, currentVersionNo\)/)
    assert.doesNotMatch(source, /text-profit|text-loss|bg-profit|bg-loss/)
})

test('decisionsAPI covers every /api/decisions route in baseline OpenAPI snapshot and excludes price evidence', () => {
    const openapi = JSON.parse(
        readFileSync(resolve(repoRoot, 'backend/openapi/journal-baseline.openapi.json'), 'utf8'),
    ) as { paths: Record<string, Record<string, unknown>> }

    const decisionRoutes = Object.entries(openapi.paths)
        .filter(([path]) => path.startsWith('/api/decisions'))
        .flatMap(([path, ops]) => Object.keys(ops).map((method) => `${method.toUpperCase()} ${path}`))
        .sort()

    const expectedRoutes = [
        'GET /api/decisions/export',
        'GET /api/decisions/improvements',
        'GET /api/decisions/impulses',
        'GET /api/decisions/impulses/{impulse_public_id}',
        'GET /api/decisions/mirror',
        'GET /api/decisions/trade-candidates',
        'GET /api/decisions/weekly',
        'GET /api/decisions/weekly/current',
        'GET /api/decisions/weekly/{weekly_check_public_id}',
        'POST /api/decisions/improvements/{improvement_public_id}/revisions',
        'POST /api/decisions/improvements/{improvement_public_id}/withdraw',
        'POST /api/decisions/impulses',
        'POST /api/decisions/impulses/archive-overdue',
        'POST /api/decisions/impulses/{impulse_public_id}/manual-prices',
        'POST /api/decisions/impulses/{impulse_public_id}/reviews',
        'POST /api/decisions/impulses/{impulse_public_id}/revisions',
        'POST /api/decisions/impulses/{impulse_public_id}/withdraw',
        'POST /api/decisions/manual-prices/{manual_price_public_id}/revisions',
        'POST /api/decisions/manual-prices/{manual_price_public_id}/withdraw',
        'POST /api/decisions/weekly',
        'POST /api/decisions/weekly/{weekly_check_public_id}/restore',
        'POST /api/decisions/weekly/{weekly_check_public_id}/revisions',
        'POST /api/decisions/weekly/{weekly_check_public_id}/withdraw',
    ].sort()

    assert.deepEqual(decisionRoutes, expectedRoutes)
    assert.equal(
        Object.keys(openapi.paths).some((path) => path.startsWith('/api/decision-price-evidence')),
        false,
    )
})

test('ImpulseForm enforces required symbol, un-preselected action & trigger chips, and sticky CTA', () => {
    const formSource = readSource('components/decisions/ImpulseForm.tsx')
    const newPageSource = readSource('app/(product)/decisions/new/page.tsx')
    const contrarianSource = readSource('components/decisions/ContrarianPrompt.tsx')

    assert.match(newPageSource, /if \(!contrarianAnswer\)/)
    assert.match(contrarianSource, /CONTRARIAN_PROMPT_QUESTION/)
    assert.match(contrarianSource, /min-h-\[52px\] w-full/)
    assert.match(formSource, /useState<IntendedAction \| null>\(null\)/)
    assert.match(formSource, /useState<TriggerType \| null>\(null\)/)
    assert.match(formSource, /id="impulse-symbol"/)
    assert.match(formSource, /grid grid-cols-2 gap-2/)
    assert.match(formSource, /data-testid="impulse-sticky-bar"/)
    assert.match(formSource, /先等待/)
})

test('decision UI uses semantic color tokens only and avoids hardcoded colors or legacy palette', () => {
    const files = [
        ...listTsFiles('app/(product)/decisions'),
        ...listTsFiles('components/decisions'),
    ]
    assert.ok(files.length >= 12)

    for (const file of files) {
        const source = readFileSync(file, 'utf8')
        assert.doesNotMatch(source, /#[0-9a-fA-F]{3,8}\b/, `hardcoded hex color in ${file}`)
        assert.doesNotMatch(source, /\b(?:bg|text|border)-(?:primary|accent|gray|slate|zinc|neutral|red|green|blue|amber|emerald|rose|indigo)-\d+/, `legacy/raw palette in ${file}`)
    }
})

test('command palette and timeline header expose decisions entries while keeping daily accessible', () => {
    const palette = readSource('components/navigation/CommandPalette.tsx')
    const timelineHeader = readSource('components/timeline/workbench/TimelineWorkbenchHeader.tsx')

    assert.match(palette, /id: 'nav-decisions'/)
    assert.match(palette, /id: 'nav-daily'/)
    assert.match(palette, /id: 'act-impulse'/)
    assert.match(palette, /href: '\/decisions\/new'/)
    assert.match(timelineHeader, /href="\/decisions\/new"/)
    assert.match(timelineHeader, /记冲动/)
    assert.match(timelineHeader, /记一笔/)
})

test('new impulse save invalidates list, weekly, and mirror caches and trade picker allows removing inactive links', () => {
    const newPage = readSource('app/(product)/decisions/new/page.tsx')
    const reviewDialog = readSource('components/decisions/ImpulseReviewDialog.tsx')
    const tradePicker = readSource('components/decisions/TradeEventPicker.tsx')
    const pricePanel = readSource('components/decisions/PriceEvidencePanel.tsx')

    assert.match(newPage, /queryClient\.setQueryData\(\['decision-impulse', token, detail\.public_id\], detail\)/)
    assert.match(newPage, /queryClient\.invalidateQueries\(\{ queryKey: \['decisions-impulses'\] \}\)/)
    assert.match(newPage, /queryClient\.invalidateQueries\(\{ queryKey: \['decisions-impulses-open'\] \}\)/)
    assert.match(newPage, /queryClient\.invalidateQueries\(\{ queryKey: \['decisions-weekly-current'\] \}\)/)
    assert.match(newPage, /queryClient\.invalidateQueries\(\{ queryKey: \['decision-mirror'\] \}\)/)

    assert.match(reviewDialog, /existingLinks=\{impulse\.current\.links\}/)
    assert.match(tradePicker, /selectedOutsideCandidates/)
    assert.match(tradePicker, /getLinkInactiveReasonLabel/)
    assert.match(tradePicker, /removeSelectedId/)

    assert.match(pricePanel, /snapshot\.target_date/)
})
