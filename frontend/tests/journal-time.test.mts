import assert from 'node:assert/strict'
import test from 'node:test'
import {
    journalTimeInput,
    normalizePickerLocalMinute,
    tradeTimeMinute,
} from '../lib/journal-time.ts'

test('trade minutes use profile calendar dates across midnight and DST', () => {
    const instant = '2026-07-17T16:15:37.456Z'
    assert.equal(tradeTimeMinute(instant, 'UTC'), '2026-07-17T16:15')
    assert.equal(tradeTimeMinute(instant, 'Asia/Shanghai'), '2026-07-18T00:15')
    assert.equal(tradeTimeMinute(instant, 'America/New_York'), '2026-07-17T12:15')
    assert.equal(tradeTimeMinute('2026-01-17T16:15:37Z', 'America/New_York'), '2026-01-17T11:15')
    assert.equal(journalTimeInput('2026-07-17T16:00:05Z', 'Asia/Shanghai'), '2026-07-18T00:00:05')
})

test('leave edited local times intact for server-side DST validation', () => {
    for (const minute of ['2026-03-08T02:30', '2026-11-01T01:30']) {
        assert.equal(tradeTimeMinute(minute, 'America/New_York'), minute)
    }
    // Seconds-bearing profile-local values stay local instead of shifting via device timezone.
    assert.equal(tradeTimeMinute('2026-07-18T00:15:42', 'Asia/Shanghai'), '2026-07-18T00:15')
})

test('normalizePickerLocalMinute produces valid HH:MM local values and rejects invalid times', () => {
    assert.equal(normalizePickerLocalMinute('2026-12-23', '00:05'), '2026-12-23T00:05')
    assert.equal(normalizePickerLocalMinute('2026-12-23', '09:30:45'), '2026-12-23T09:30')
    assert.equal(normalizePickerLocalMinute('2026-12-23', '23:59:59.123'), '2026-12-23T23:59')
    assert.equal(normalizePickerLocalMinute('2026-12-23', '24:00'), null)
    assert.equal(normalizePickerLocalMinute('2026-12-23', ''), null)
    assert.equal(normalizePickerLocalMinute('', '09:30'), null)
    assert.equal(normalizePickerLocalMinute('2026-12-23', '9:30'), null)
})
