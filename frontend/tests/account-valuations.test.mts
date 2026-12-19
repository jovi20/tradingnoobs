import test from 'node:test'
import assert from 'node:assert/strict'
import { formatValuationAmount, valuationTimeInput } from '../lib/adapters/account-valuations.ts'

test('snapshot formatting preserves exact decimal strings including signed and zero values', () => {
    assert.equal(formatValuationAmount('999999999999.12345678'), '999,999,999,999.12345678')
    assert.equal(formatValuationAmount('-0.00000001'), '-0.00000001')
    assert.equal(formatValuationAmount('0.00000000'), '0.00')
    assert.equal(formatValuationAmount('12500.50000000'), '12,500.50')
})
test('snapshot inputs use the user timezone rather than browser timezone', () => {
    assert.equal(valuationTimeInput('2026-01-01T23:12:34Z', 'Asia/Shanghai'), '2026-01-02T07:12:34')
    assert.equal(valuationTimeInput('2026-01-01T23:12:34Z', 'America/New_York'), '2026-01-01T18:12:34')
})
