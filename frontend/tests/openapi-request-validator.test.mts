import assert from 'node:assert/strict'
import test from 'node:test'

import {
    assertValidOpenApiRequest,
    formatOpenApiValidationFailure,
    validateOpenApiRequest,
} from '../lib/testing/openapi-request-validator.mjs'

test('validator rejects null passed to non-nullable string fields (reproducing ResearchExecutionCheckCreate 422)', () => {
    const result = validateOpenApiRequest({
        method: 'POST',
        path: '/api/research/checks',
        body: {
            brief_id: '2026-12-14-morning',
            subject_label: null,
            excerpt: '事后补记核对',
            personal_plan: null,
            plan_timing: 'POST_HOC',
            execution_status: 'NO_ACTION_PLANNED',
            reflection_note: null,
            next_improvement: null,
            linked_position_public_ids: [],
        },
    })

    assert.equal(result.ok, false)
    assert.equal(result.matchedOperation, 'POST /api/research/checks')
    const errorFields = new Set(result.errors.map((err) => err.loc.join('.')))
    assert.equal(errorFields.has('body.subject_label'), true)
    assert.equal(errorFields.has('body.personal_plan'), true)
    assert.equal(errorFields.has('body.reflection_note'), true)
    assert.equal(errorFields.has('body.next_improvement'), true)
    assert.match(formatOpenApiValidationFailure(result), /body\.subject_label/)
})

test('validator accepts ResearchExecutionCheckCreate with empty strings for optional fields', () => {
    const result = validateOpenApiRequest({
        method: 'POST',
        path: '/api/research/checks',
        body: {
            brief_id: '2026-12-14-morning',
            subject_label: '',
            excerpt: '事后补记核对',
            personal_plan: '',
            plan_timing: 'POST_HOC',
            execution_status: 'NO_ACTION_PLANNED',
            reflection_note: '',
            next_improvement: '',
            linked_position_public_ids: [],
            brief_date: '2026-12-14',
            coverage_date: null,
            source_revision: null,
        },
    })

    assert.equal(result.ok, true, formatOpenApiValidationFailure(result))
})

test('validator rejects strings exceeding maxLength (e.g. 81 chars on subject_label)', () => {
    const result = validateOpenApiRequest({
        method: 'POST',
        path: '/api/research/checks',
        body: {
            brief_id: '2026-12-14-morning',
            subject_label: 'a'.repeat(81),
            excerpt: '研究原文片段',
            execution_status: 'NO_ACTION_PLANNED',
        },
    })

    assert.equal(result.ok, false)
    assert.equal(
        result.errors.some((err) => err.loc.join('.') === 'body.subject_label' && err.type === 'string_too_long'),
        true,
    )
})

test('validator rejects extra fields when additionalProperties is false (extra="forbid")', () => {
    const result = validateOpenApiRequest({
        method: 'POST',
        path: '/api/decisions/impulses',
        body: {
            contrarian_answer: 'WOULD_NOT_BUY',
            symbol: 'NVDA',
            market: 'US',
            intended_action: 'BUY',
            trigger_type: 'SURGE_CHASE',
            unexpected_extra_field: 'boom',
        },
    })

    assert.equal(result.ok, false)
    assert.equal(
        result.errors.some((err) => err.loc.join('.') === 'body.unexpected_extra_field' && err.type === 'extra_forbidden'),
        true,
    )
})

test('validator rejects missing required fields on body and required headers', () => {
    const missingBodyField = validateOpenApiRequest({
        method: 'POST',
        path: '/api/account-valuations/snap-1/revisions',
        body: {
            amount: '123.45',
            currency: 'USD',
            as_of: '2026-12-19T10:30:00',
            note: '',
        },
    })

    assert.equal(missingBodyField.ok, false)
    assert.equal(missingBodyField.matchedOperation, 'POST /api/account-valuations/{snapshot_public_id}/revisions')
    assert.equal(
        missingBodyField.errors.some((err) => err.loc.join('.') === 'body.reason' && err.type === 'missing'),
        true,
    )

    const missingHeader = validateOpenApiRequest({
        method: 'POST',
        path: '/api/trading-positions/pos-1/events',
        headers: {},
        body: {
            event_type: 'ADD',
            quantity: 1,
            price: 100,
            occurred_at: '2026-07-17T09:45',
            currency: 'USD',
        },
    })

    assert.equal(missingHeader.ok, false)
    assert.equal(
        missingHeader.errors.some((err) => err.loc.join('.') === 'header.Idempotency-Key' && err.type === 'missing'),
        true,
    )
})

test('validator rejects invalid enum values, invalid dates, invalid date-times, and out-of-range numbers', () => {
    const invalidEnum = validateOpenApiRequest({
        method: 'POST',
        path: '/api/decisions/impulses',
        body: {
            contrarian_answer: 'MAYBE_LATER',
            symbol: 'NVDA',
            market: 'US',
            intended_action: 'BUY',
            trigger_type: 'SURGE_CHASE',
            cooldown_hours: 721,
        },
    })

    assert.equal(invalidEnum.ok, false)
    assert.equal(
        invalidEnum.errors.some((err) => err.loc.join('.') === 'body.contrarian_answer' && err.type === 'enum'),
        true,
    )
    assert.equal(
        invalidEnum.errors.some((err) => err.loc.join('.') === 'body.cooldown_hours' && err.type === 'less_than_equal'),
        true,
    )

    const invalidDate = validateOpenApiRequest({
        method: 'POST',
        path: '/api/decisions/impulses/imp-1/manual-prices',
        body: {
            kind: 'PRICE_OBSERVATION',
            observed_date: '2026-02-30',
            price: '128.40',
            currency: 'USD',
            touch_result: null,
            source_note: 'IBKR',
        },
    })

    assert.equal(invalidDate.ok, false)
    assert.equal(
        invalidDate.errors.some((err) => err.loc.join('.') === 'body.observed_date' && err.type === 'date_parsing'),
        true,
    )

    const invalidDateTime = validateOpenApiRequest({
        method: 'POST',
        path: '/api/decisions/impulses',
        body: {
            contrarian_answer: 'WOULD_NOT_BUY',
            symbol: 'NVDA',
            market: 'US',
            intended_action: 'BUY',
            trigger_type: 'SURGE_CHASE',
            backfill: {
                occurred_at: '2026-12-19T24:05',
                reason: '事后补记',
            },
        },
    })

    assert.equal(invalidDateTime.ok, false)
    assert.equal(
        invalidDateTime.errors.some((err) => err.loc.join('.') === 'body.backfill.occurred_at' && err.type === 'datetime_parsing'),
        true,
    )
})

test('validator supports path parameter templates, Decimal anyOf, local/UTC ISO date-times, query params, and throws via assertValidOpenApiRequest', () => {
    const validLink = assertValidOpenApiRequest({
        method: 'POST',
        path: '/api/research/positions/pos-truth-1/links',
        body: {
            brief_id: '2026-12-14-morning',
            position_event_public_id: null,
            excerpt: '原文摘录',
            locator: '',
            personal_plan: '',
        },
    })
    assert.equal(validLink.matchedOperation, 'POST /api/research/positions/{position_public_id}/links')

    const validValuation = assertValidOpenApiRequest({
        method: 'POST',
        path: '/api/account-valuations/accounts/ibkr',
        headers: { 'idempotency-key': 'idem-1' },
        body: {
            amount: '12345.12345678',
            currency: 'USD',
            as_of: '2026-12-19T09:30:00',
            note: '',
        },
    })
    assert.equal(validValuation.matchedOperation, 'POST /api/account-valuations/accounts/{account_public_id}')

    const badQuery = validateOpenApiRequest({
        method: 'GET',
        path: '/api/research/index?limit=9999',
    })
    assert.equal(badQuery.ok, false)
    assert.equal(
        badQuery.errors.some((err) => err.loc.join('.') === 'query.limit' && err.type === 'less_than_equal'),
        true,
    )

    assert.throws(
        () =>
            assertValidOpenApiRequest({
                method: 'POST',
                path: '/api/research/positions/pos-truth-1/links',
                body: {
                    brief_id: '2026-12-14-morning',
                    excerpt: '原文摘录',
                    locator: null,
                },
            }),
        /body\.locator/,
    )
})
