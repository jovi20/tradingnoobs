import assert from 'node:assert/strict'
import { readFileSync } from 'node:fs'
import path from 'node:path'
import test from 'node:test'
import { fileURLToPath } from 'node:url'

import { ApiRequestError, authAPI, positionsAPI, resolveApiError } from '../lib/api.ts'
import { getLocalizedAuthError } from '../lib/authErrors.ts'
import { assertValidOpenApiRequest } from '../lib/testing/openapi-request-validator.mjs'

const testDir = path.dirname(fileURLToPath(import.meta.url))
const frontendRoot = path.resolve(testDir, '..')

function readSource(relativePath: string): string {
    return readFileSync(path.resolve(frontendRoot, relativePath), 'utf8')
}

test('authAPI.login routes 422 arrays and 429 structured errors through resolveApiError without [object Object]', async () => {
    const originalFetch = globalThis.fetch
    try {
        globalThis.fetch = (async () =>
            new Response(
                JSON.stringify({
                    detail: {
                        code: 'AUTH_RATE_LIMITED',
                        message: 'Too many login attempts',
                    },
                }),
                { status: 429, headers: { 'Content-Type': 'application/json' } },
            )) as typeof fetch

        await assert.rejects(
            authAPI.login('user@example.com', 'secret'),
            (err: unknown) => {
                assert.ok(err instanceof ApiRequestError)
                assert.equal(err.status, 429)
                assert.equal(err.code, 'AUTH_RATE_LIMITED')
                assert.equal(getLocalizedAuthError(err, '登录失败'), '尝试次数过多，请稍后再试')
                return true
            },
        )

        globalThis.fetch = (async () =>
            new Response(
                JSON.stringify({
                    detail: [
                        { type: 'missing', loc: ['body', 'username'], msg: 'Field required' },
                    ],
                }),
                { status: 422, headers: { 'Content-Type': 'application/json' } },
            )) as typeof fetch

        await assert.rejects(
            authAPI.login('', 'secret'),
            (err: unknown) => {
                assert.ok(err instanceof ApiRequestError)
                assert.equal(err.status, 422)
                assert.equal(err.message, '缺少必填字段（username）')
                assert.equal(getLocalizedAuthError(err, '登录失败'), '缺少必填字段（username）')
                assert.doesNotMatch(err.message, /\[object Object\]/)
                return true
            },
        )
    } finally {
        globalThis.fetch = originalFetch
    }
})

test('positionsAPI.updateTradingPositionEventNarrative calls canonical OpenAPI /narrative route', async () => {
    const originalFetch = globalThis.fetch
    const calls: Array<{ url: string; method?: string; body?: unknown }> = []
    globalThis.fetch = (async (input: string | URL | Request, init?: RequestInit) => {
        calls.push({
            url: String(input),
            method: init?.method,
            body: init?.body ? JSON.parse(String(init.body)) : undefined,
        })
        return new Response(JSON.stringify({ data: {}, meta: {} }), {
            status: 200,
            headers: { 'Content-Type': 'application/json' },
        })
    }) as typeof fetch

    try {
        await positionsAPI.updateTradingPositionEventNarrative('tok', 'pos-1', 'evt-1', {
            reason: '复盘说明',
            confidence: 4,
        })
    } finally {
        globalThis.fetch = originalFetch
    }

    assert.equal(calls.length, 1)
    const pathname = new URL(calls[0].url).pathname
    assert.equal(pathname, '/api/trading-positions/pos-1/events/evt-1/narrative')
    const validated = assertValidOpenApiRequest({
        method: calls[0].method || 'PATCH',
        path: pathname,
        body: calls[0].body,
    })
    assert.equal(
        validated.matchedOperation,
        'PATCH /api/trading-positions/{position_public_id}/events/{event_public_id}/narrative',
    )
})

test('resolveApiError maps numeric range and decimal/int 422 errors with field names', () => {
    assert.deepEqual(
        resolveApiError(
            {
                detail: [
                    { type: 'greater_than', loc: ['body', 'amount'], msg: 'Invalid request value' },
                ],
            },
            422,
        ),
        { message: '数值超出允许范围（amount）' },
    )
    assert.deepEqual(
        resolveApiError(
            {
                detail: [
                    { type: 'int_from_float', loc: ['body', 'rollout_percentage'], msg: 'Invalid request value' },
                ],
            },
            422,
        ),
        { message: '数字格式无效（rollout_percentage）' },
    )
})

test('audit fixes prevent 422 traps across transaction, trade entry, strategy, reversal, and admin forms', () => {
    const txForm = readSource('components/TransactionForm.tsx')
    assert.match(txForm, /journalTimeInput/)
    assert.doesNotMatch(txForm, /new Date\(\)\.toISOString\(\)\.slice\(0,\s*16\)/)
    assert.doesNotMatch(txForm, /parseFloat\(e\.target\.value\)/)
    assert.match(txForm, /parsedAmount <= 0/)
    assert.doesNotMatch(txForm, /alert\('添加流水失败，请稍后重试'\)/)

    const txList = readSource('components/TransactionList.tsx')
    assert.match(txList, /trimmedReason\.length > 1000/)
    assert.doesNotMatch(txList, /alert\('冲正流水失败，请稍后重试'\)/)

    const newPos = readSource('app/(product)/positions/new/page.tsx')
    assert.match(newPos, /entryPrice <= 0/)
    assert.match(newPos, /quantity <= 0/)
    assert.match(newPos, /id="position-entry-price"[\s\S]{0,160}?min="/)
    assert.match(newPos, /id="position-quantity"[\s\S]{0,160}?min="/)

    const addBatch = readSource('app/(product)/positions/[id]/add-batch/page.tsx')
    assert.match(addBatch, /parsedPrice <= 0/)
    assert.match(addBatch, /parsedQuantity <= 0/)
    assert.match(addBatch, /id="trade-price"[\s\S]{0,160}?min="/)
    assert.match(addBatch, /id="trade-quantity"[\s\S]{0,160}?min="/)

    const strategies = readSource('app/(product)/strategies/page.tsx')
    assert.match(strategies, /setFormError\(/)
    assert.match(strategies, /setPageError\(/)

    const adminOps = readSource('app/(admin)/admin/ops/page.tsx')
    assert.match(adminOps, /Number\.isInteger\(parsedRollout\)/)
    assert.match(adminOps, /parsedRollout < 0 \|\| parsedRollout > 100/)
    assert.match(adminOps, /max=\{100\}[\s\S]{0,60}?step=\{1\}/)

    const lifecycleModals = readSource('components/positions/lifecycle/LifecycleModals.tsx')
    assert.match(lifecycleModals, /event\.target\.value \? Number\(event\.target\.value\) : undefined/)
})
