import assert from 'node:assert/strict'
import test from 'node:test'
import { tradeTimeMinute } from '../lib/journal-time.ts'

test('trade minutes use profile calendar dates across midnight and DST', () => {
    const instant = '2026-07-17T16:15:37.456Z'
    assert.equal(tradeTimeMinute(instant, 'UTC'), '2026-07-17T16:15')
    assert.equal(tradeTimeMinute(instant, 'Asia/Shanghai'), '2026-07-18T00:15')
    assert.equal(tradeTimeMinute(instant, 'America/New_York'), '2026-07-17T12:15')
    assert.equal(tradeTimeMinute('2026-01-17T16:15:37Z', 'America/New_York'), '2026-01-17T11:15')
})

test('leave edited local times intact for server-side DST validation', () => {
    for (const minute of ['2026-03-08T02:30', '2026-11-01T01:30']) {
        assert.equal(tradeTimeMinute(minute, 'America/New_York'), minute)
    }
})
