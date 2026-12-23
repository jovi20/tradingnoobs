import assert from 'node:assert/strict'
import { readFileSync } from 'node:fs'
import path from 'node:path'
import test from 'node:test'
import { fileURLToPath } from 'node:url'

import { OPENAPI_STRING_MAX_LENGTHS } from '../lib/generated/openapi-schema.ts'

const testDir = path.dirname(fileURLToPath(import.meta.url))
const frontendRoot = path.resolve(testDir, '..')

function readSource(relativePath: string): string {
    return readFileSync(path.resolve(frontendRoot, relativePath), 'utf8')
}

function escapeRegExp(text: string): string {
    return text.replace(/[.*+?^${}()|[\]\\]/g, '\\$&')
}

function assertElementMaxLength(
    source: string,
    fileLabel: string,
    anchor: string,
    expectedMaxLength: number,
) {
    const pattern = new RegExp(
        `${escapeRegExp(anchor)}[\\s\\S]{0,400}?maxLength=\\{(\\d+)\\}`,
    )
    const match = pattern.exec(source)
    assert.ok(
        match,
        `${fileLabel}: expected maxLength={${expectedMaxLength}} near ${anchor}`,
    )
    assert.equal(
        Number(match[1]),
        expectedMaxLength,
        `${fileLabel}: maxLength near ${anchor} drifted (found ${match[1]}, OpenAPI says ${expectedMaxLength})`,
    )
}

test('research form maxLength constraints stay synced with OPENAPI_STRING_MAX_LENGTHS', () => {
    const checkSource = readSource('components/research/BriefExecutionCheckSection.tsx')
    const checkLimits = OPENAPI_STRING_MAX_LENGTHS.ResearchExecutionCheckCreate
    assertElementMaxLength(checkSource, 'BriefExecutionCheckSection.tsx', 'id="check-subject"', checkLimits.subject_label)
    assertElementMaxLength(checkSource, 'BriefExecutionCheckSection.tsx', 'id="check-excerpt"', checkLimits.excerpt)
    assertElementMaxLength(checkSource, 'BriefExecutionCheckSection.tsx', 'id="check-plan"', checkLimits.personal_plan)
    assertElementMaxLength(checkSource, 'BriefExecutionCheckSection.tsx', 'id="check-reflection"', checkLimits.reflection_note)
    assertElementMaxLength(checkSource, 'BriefExecutionCheckSection.tsx', 'id="check-improvement"', checkLimits.next_improvement)

    const linkSource = readSource('components/research/PositionResearchSection.tsx')
    const linkLimits = OPENAPI_STRING_MAX_LENGTHS.PositionResearchLinkCreate
    const linkUpdateLimits = OPENAPI_STRING_MAX_LENGTHS.PositionResearchLinkUpdate
    assertElementMaxLength(linkSource, 'PositionResearchSection.tsx', 'value={manualBriefId}', linkLimits.brief_id)
    assertElementMaxLength(linkSource, 'PositionResearchSection.tsx', 'id="research-link-excerpt"', linkLimits.excerpt)
    assertElementMaxLength(linkSource, 'PositionResearchSection.tsx', 'id="research-link-plan"', linkLimits.personal_plan)
    assertElementMaxLength(linkSource, 'PositionResearchSection.tsx', 'value={editExcerpt}', linkUpdateLimits.excerpt)
    assertElementMaxLength(linkSource, 'PositionResearchSection.tsx', 'value={editPlan}', linkUpdateLimits.personal_plan)
})

test('decision journal form maxLength constraints stay synced with OPENAPI_STRING_MAX_LENGTHS', () => {
    const impulseForm = readSource('components/decisions/ImpulseForm.tsx')
    assertElementMaxLength(impulseForm, 'ImpulseForm.tsx', 'id="impulse-symbol"', OPENAPI_STRING_MAX_LENGTHS.ImpulseCreate.symbol)
    assertElementMaxLength(impulseForm, 'ImpulseForm.tsx', 'id="impulse-trigger-note"', OPENAPI_STRING_MAX_LENGTHS.ImpulseCreate.trigger_note)
    assertElementMaxLength(impulseForm, 'ImpulseForm.tsx', 'id="impulse-intent-note"', OPENAPI_STRING_MAX_LENGTHS.ImpulseCreate.intent_note)
    assertElementMaxLength(impulseForm, 'ImpulseForm.tsx', 'id="impulse-backfill-reason"', OPENAPI_STRING_MAX_LENGTHS.Backfill.reason)
    assert.match(
        impulseForm,
        new RegExp(`maxLength=\\{${OPENAPI_STRING_MAX_LENGTHS['SeenPrice-Input'].source}\\}[\\s\\S]{0,160}?value=\\{seenPriceSource\\}`),
    )

    const impulseRev = readSource('components/decisions/ImpulseRevisionDialog.tsx')
    assertElementMaxLength(impulseRev, 'ImpulseRevisionDialog.tsx', 'id="revise-symbol"', OPENAPI_STRING_MAX_LENGTHS.ImpulseRevision.symbol)
    assertElementMaxLength(impulseRev, 'ImpulseRevisionDialog.tsx', 'id="revise-trigger-note"', OPENAPI_STRING_MAX_LENGTHS.ImpulseRevision.trigger_note)
    assertElementMaxLength(impulseRev, 'ImpulseRevisionDialog.tsx', 'id="revise-intent-note"', OPENAPI_STRING_MAX_LENGTHS.ImpulseRevision.intent_note)
    assertElementMaxLength(impulseRev, 'ImpulseRevisionDialog.tsx', 'id="revise-reason"', OPENAPI_STRING_MAX_LENGTHS.ImpulseRevision.reason)
    assert.match(
        impulseRev,
        new RegExp(`maxLength=\\{${OPENAPI_STRING_MAX_LENGTHS['SeenPrice-Input'].source}\\}[\\s\\S]{0,160}?value=\\{seenPriceSource\\}`),
    )

    const impulseReview = readSource('components/decisions/ImpulseReviewDialog.tsx')
    assertElementMaxLength(impulseReview, 'ImpulseReviewDialog.tsx', 'id="review-pending-link-note"', OPENAPI_STRING_MAX_LENGTHS.ImpulseReview.pending_link_note)
    assertElementMaxLength(impulseReview, 'ImpulseReviewDialog.tsx', 'id="review-note"', OPENAPI_STRING_MAX_LENGTHS.ImpulseReview.review_note)
    assertElementMaxLength(impulseReview, 'ImpulseReviewDialog.tsx', 'id="review-change-reason"', OPENAPI_STRING_MAX_LENGTHS.ImpulseReview.reason)

    const impulseWithdraw = readSource('components/decisions/ImpulseWithdrawDialog.tsx')
    assertElementMaxLength(impulseWithdraw, 'ImpulseWithdrawDialog.tsx', 'id="withdraw-impulse-reason"', OPENAPI_STRING_MAX_LENGTHS.Withdraw.reason)

    const manualPrice = readSource('components/decisions/ManualPriceForm.tsx')
    assertElementMaxLength(manualPrice, 'ManualPriceForm.tsx', 'id="manual-price-source"', OPENAPI_STRING_MAX_LENGTHS.ManualPriceCreate.source_note)
    assertElementMaxLength(manualPrice, 'ManualPriceForm.tsx', 'id="manual-price-reason"', OPENAPI_STRING_MAX_LENGTHS.ManualPriceRevision.reason)

    const weeklyForm = readSource('components/decisions/WeeklyCheckForm.tsx')
    assertElementMaxLength(weeklyForm, 'WeeklyCheckForm.tsx', 'id="weekly-went-well"', OPENAPI_STRING_MAX_LENGTHS.WeeklyCheckCreate.went_well)
    assertElementMaxLength(weeklyForm, 'WeeklyCheckForm.tsx', 'id="weekly-recurring-issue"', OPENAPI_STRING_MAX_LENGTHS.WeeklyCheckCreate.recurring_issue)
    assertElementMaxLength(weeklyForm, 'WeeklyCheckForm.tsx', 'id="weekly-revise-well"', OPENAPI_STRING_MAX_LENGTHS.WeeklyCheckRevision.went_well)
    assertElementMaxLength(weeklyForm, 'WeeklyCheckForm.tsx', 'id="weekly-revise-issue"', OPENAPI_STRING_MAX_LENGTHS.WeeklyCheckRevision.recurring_issue)
    assertElementMaxLength(weeklyForm, 'WeeklyCheckForm.tsx', 'id="weekly-revise-reason"', OPENAPI_STRING_MAX_LENGTHS.WeeklyCheckRevision.reason)
    assertElementMaxLength(weeklyForm, 'WeeklyCheckForm.tsx', 'id="weekly-action-reason"', OPENAPI_STRING_MAX_LENGTHS.Withdraw.reason)
    assertElementMaxLength(weeklyForm, 'WeeklyCheckForm.tsx', 'id="weekly-new-improvement-text"', OPENAPI_STRING_MAX_LENGTHS.ImprovementChoice.text)

    const improvementCard = readSource('components/decisions/ImprovementCard.tsx')
    assertElementMaxLength(improvementCard, 'ImprovementCard.tsx', 'id="improvement-revise-text"', OPENAPI_STRING_MAX_LENGTHS.ImprovementRevision.text)
    assertElementMaxLength(improvementCard, 'ImprovementCard.tsx', 'id="improvement-revise-reason"', OPENAPI_STRING_MAX_LENGTHS.ImprovementRevision.reason)
    assertElementMaxLength(improvementCard, 'ImprovementCard.tsx', 'id="improvement-withdraw-reason"', OPENAPI_STRING_MAX_LENGTHS.Withdraw.reason)
})

test('account valuation, account, strategy, journal, and reversal forms match OPENAPI_STRING_MAX_LENGTHS', () => {
    const assetsPage = readSource('app/(product)/assets/page.tsx')
    assertElementMaxLength(assetsPage, 'assets/page.tsx', '估值说明（选填）', OPENAPI_STRING_MAX_LENGTHS.ValuationCreate.note)
    assertElementMaxLength(assetsPage, 'assets/page.tsx', '修订原因', OPENAPI_STRING_MAX_LENGTHS.ValuationRevision.reason)

    const settingsPage = readSource('app/(product)/settings/page.tsx')
    assertElementMaxLength(settingsPage, 'settings/page.tsx', '账户名称</span>', OPENAPI_STRING_MAX_LENGTHS.TradingAccountCreate.name)
    assertElementMaxLength(settingsPage, 'settings/page.tsx', '券商</span>', OPENAPI_STRING_MAX_LENGTHS.TradingAccountCreate.broker)

    const accountDetailPage = readSource('app/(product)/settings/accounts/[id]/page.tsx')
    assertElementMaxLength(accountDetailPage, 'settings/accounts/[id]/page.tsx', 'id="account-name"', OPENAPI_STRING_MAX_LENGTHS.TradingAccountUpdate.name)
    assertElementMaxLength(accountDetailPage, 'settings/accounts/[id]/page.tsx', 'id="account-broker"', OPENAPI_STRING_MAX_LENGTHS.TradingAccountUpdate.broker)

    const strategiesPage = readSource('app/(product)/strategies/page.tsx')
    assertElementMaxLength(strategiesPage, 'strategies/page.tsx', 'id="name"', OPENAPI_STRING_MAX_LENGTHS.StrategyCreate.name)

    const dailyPage = readSource('app/(product)/daily/page.tsx')
    assertElementMaxLength(dailyPage, 'daily/page.tsx', 'value={newNote}', OPENAPI_STRING_MAX_LENGTHS.JournalEntryCreate.content)

    const txList = readSource('components/TransactionList.tsx')
    assert.match(
        txList,
        new RegExp(`trimmedReason\\.length\\s*>\\s*${OPENAPI_STRING_MAX_LENGTHS.FinancialFactReverseCreate.reason}\\b`),
    )

    const positionDetail = readSource('app/(product)/positions/[id]/page.tsx')
    assert.match(
        positionDetail,
        new RegExp(`trimmedReason\\.length\\s*>\\s*${OPENAPI_STRING_MAX_LENGTHS.TradingPositionTradeEventReverseCreate.reason}\\b`),
    )
    assert.match(
        positionDetail,
        new RegExp(`trimmedReason\\.length\\s*>\\s*${OPENAPI_STRING_MAX_LENGTHS.TradingPositionVoidCreate.reason}\\b`),
    )
})
