import assert from 'node:assert/strict'
import { readFile } from 'node:fs/promises'
import path from 'node:path'
import test from 'node:test'

import type {
    ValuationCreateInput,
    ValuationRevisionInput,
} from '../lib/api/account-valuations.ts'
import type {
    ArchiveOverdueInput,
    BackfillInput,
    DecisionWithdrawInput,
    ImprovementChoiceInput,
    ImprovementRevisionInput,
    ImpulseCreateInput,
    ImpulseReviewInput,
    ImpulseRevisionInput,
    ManualPriceCreateInput,
    ManualPriceRevisionInput,
    ManualPriceWithdrawInput,
    SeenPrice,
    WeeklyCheckCreateInput,
    WeeklyCheckRestoreInput,
    WeeklyCheckRevisionInput,
} from '../lib/api/decisions.ts'
import type {
    PositionResearchLinkCreateInput,
    PositionResearchLinkUpdateInput,
    ResearchExecutionCheckCreateInput,
    ResearchExecutionCheckUpdateInput,
    researchAPI,
} from '../lib/api/research.ts'
import {
    OPENAPI_STRING_MAX_LENGTHS,
    type OpenAPIRequestBodies,
    type OpenAPISchemas,
} from '../lib/generated/openapi-schema.ts'

// Compile-time assertions:
// 1. AssertAssignable<From, To> guarantees every required field is present and every field type
//    (including non-nullable `string` vs `string | null`, enums, and Decimal `number | string`) matches OpenAPI.
// 2. AssertNoExcessKeys<From, To> guarantees frontend request types do not declare extra properties
//    rejected by Pydantic `extra="forbid"`.
type AssertTrue<T extends true> = T
type AssertAssignable<From extends To, To> = [From] extends [To] ? true : false
type AssertNoExcessKeys<From, To> = Exclude<keyof From, keyof To> extends never ? true : false
type AssertRequestSync<From extends To, To> = AssertNoExcessKeys<From, To> extends true ? true : false

// Research write contracts
type _ResearchLinkCreateSync = AssertRequestSync<
    PositionResearchLinkCreateInput,
    OpenAPIRequestBodies['POST /api/research/positions/{position_public_id}/links']
>
type _ResearchLinkUpdateSync = AssertRequestSync<
    PositionResearchLinkUpdateInput,
    OpenAPIRequestBodies['PATCH /api/research/links/{link_public_id}']
>
type _ResearchCheckCreateSync = AssertRequestSync<
    ResearchExecutionCheckCreateInput,
    OpenAPIRequestBodies['POST /api/research/checks']
>
type _ResearchCheckUpdateSync = AssertRequestSync<
    ResearchExecutionCheckUpdateInput,
    OpenAPIRequestBodies['PATCH /api/research/checks/{check_public_id}']
>
type _CrossReviewPreviewSync = AssertRequestSync<
    Parameters<typeof researchAPI.previewCrossReview>[0],
    OpenAPIRequestBodies['POST /api/research/cross-review/preview']
>

// Decisions write contracts
type _SeenPriceSync = AssertRequestSync<SeenPrice, OpenAPISchemas['SeenPrice-Input']>
type _BackfillSync = AssertRequestSync<BackfillInput, OpenAPISchemas['Backfill']>
type _ImpulseCreateSync = AssertRequestSync<
    ImpulseCreateInput,
    OpenAPIRequestBodies['POST /api/decisions/impulses']
>
type _ImpulseRevisionSync = AssertRequestSync<
    ImpulseRevisionInput,
    OpenAPIRequestBodies['POST /api/decisions/impulses/{impulse_public_id}/revisions']
>
type _ImpulseReviewSync = AssertRequestSync<
    ImpulseReviewInput,
    OpenAPIRequestBodies['POST /api/decisions/impulses/{impulse_public_id}/reviews']
>
type _ImpulseWithdrawSync = AssertRequestSync<
    DecisionWithdrawInput,
    OpenAPIRequestBodies['POST /api/decisions/impulses/{impulse_public_id}/withdraw']
>
type _WeeklyWithdrawSync = AssertRequestSync<
    DecisionWithdrawInput,
    OpenAPIRequestBodies['POST /api/decisions/weekly/{weekly_check_public_id}/withdraw']
>
type _ImprovementWithdrawSync = AssertRequestSync<
    DecisionWithdrawInput,
    OpenAPIRequestBodies['POST /api/decisions/improvements/{improvement_public_id}/withdraw']
>
type _WeeklyRestoreSync = AssertRequestSync<
    WeeklyCheckRestoreInput,
    OpenAPIRequestBodies['POST /api/decisions/weekly/{weekly_check_public_id}/restore']
>
type _ArchiveOverdueSync = AssertRequestSync<
    ArchiveOverdueInput,
    OpenAPIRequestBodies['POST /api/decisions/impulses/archive-overdue']
>
type _ManualPriceCreateSync = AssertRequestSync<
    ManualPriceCreateInput,
    OpenAPIRequestBodies['POST /api/decisions/impulses/{impulse_public_id}/manual-prices']
>
type _ManualPriceRevisionSync = AssertRequestSync<
    ManualPriceRevisionInput,
    OpenAPIRequestBodies['POST /api/decisions/manual-prices/{manual_price_public_id}/revisions']
>
type _ManualPriceWithdrawSync = AssertRequestSync<
    ManualPriceWithdrawInput,
    OpenAPIRequestBodies['POST /api/decisions/manual-prices/{manual_price_public_id}/withdraw']
>
type _ImprovementChoiceSync = AssertRequestSync<
    ImprovementChoiceInput,
    OpenAPISchemas['ImprovementChoice']
>
type _WeeklyCheckCreateSync = AssertRequestSync<
    WeeklyCheckCreateInput,
    OpenAPIRequestBodies['POST /api/decisions/weekly']
>
type _WeeklyCheckRevisionSync = AssertRequestSync<
    WeeklyCheckRevisionInput,
    OpenAPIRequestBodies['POST /api/decisions/weekly/{weekly_check_public_id}/revisions']
>
type _ImprovementRevisionSync = AssertRequestSync<
    ImprovementRevisionInput,
    OpenAPIRequestBodies['POST /api/decisions/improvements/{improvement_public_id}/revisions']
>

// Account valuations write contracts
type _ValuationCreateSync = AssertRequestSync<
    ValuationCreateInput,
    OpenAPIRequestBodies['POST /api/account-valuations/accounts/{account_public_id}']
>
type _ValuationRevisionSync = AssertRequestSync<
    ValuationRevisionInput,
    OpenAPIRequestBodies['POST /api/account-valuations/{snapshot_public_id}/revisions']
>

// Negative compile-time proofs: ensure tsc rejects regressions immediately.
type _RejectNullOnNonNullableCheckField = AssertAssignable<
    // @ts-expect-error subject_label is non-nullable string in ResearchExecutionCheckCreate
    Omit<ResearchExecutionCheckCreateInput, 'subject_label'> & { subject_label?: string | null },
    OpenAPISchemas['ResearchExecutionCheckCreate']
>
type _RejectNullOnNonNullableLinkField = AssertAssignable<
    // @ts-expect-error locator is non-nullable string in PositionResearchLinkCreate
    Omit<PositionResearchLinkCreateInput, 'locator'> & { locator?: string | null },
    OpenAPISchemas['PositionResearchLinkCreate']
>
type _RejectMissingRequiredRevisionReason = AssertAssignable<
    // @ts-expect-error ValuationRevision requires reason: string
    ValuationCreateInput,
    OpenAPISchemas['ValuationRevision']
>
type _RejectExtraFieldOnForbidSchema = AssertTrue<
    // @ts-expect-error unexpected_extra is not declared in OpenAPI ImpulseCreate
    AssertNoExcessKeys<ImpulseCreateInput & { unexpected_extra?: string }, OpenAPISchemas['ImpulseCreate']>
>

// Keep compile-time witness types referenced so ESLint/TS never flag them as unused.
// checkSync<T> only accepts `true`, so any excess key or missing/incompatible field fails `tsc --noEmit`.
const checkSync = <T extends true>(): T => true as T
const typeSyncProofs: readonly true[] = [
    checkSync<_ResearchLinkCreateSync>(),
    checkSync<_ResearchLinkUpdateSync>(),
    checkSync<_ResearchCheckCreateSync>(),
    checkSync<_ResearchCheckUpdateSync>(),
    checkSync<_CrossReviewPreviewSync>(),
    checkSync<_SeenPriceSync>(),
    checkSync<_BackfillSync>(),
    checkSync<_ImpulseCreateSync>(),
    checkSync<_ImpulseRevisionSync>(),
    checkSync<_ImpulseReviewSync>(),
    checkSync<_ImpulseWithdrawSync>(),
    checkSync<_WeeklyWithdrawSync>(),
    checkSync<_ImprovementWithdrawSync>(),
    checkSync<_WeeklyRestoreSync>(),
    checkSync<_ArchiveOverdueSync>(),
    checkSync<_ManualPriceCreateSync>(),
    checkSync<_ManualPriceRevisionSync>(),
    checkSync<_ManualPriceWithdrawSync>(),
    checkSync<_ImprovementChoiceSync>(),
    checkSync<_WeeklyCheckCreateSync>(),
    checkSync<_WeeklyCheckRevisionSync>(),
    checkSync<_ImprovementRevisionSync>(),
    checkSync<_ValuationCreateSync>(),
    checkSync<_ValuationRevisionSync>(),
]
const negativeTypeSyncProofs: readonly (true | false)[] = [
    true as _RejectNullOnNonNullableCheckField,
    true as _RejectNullOnNonNullableLinkField,
    true as _RejectMissingRequiredRevisionReason,
    true as _RejectExtraFieldOnForbidSchema,
]

test('generated OpenAPI maxLength constants and compile-time type bindings are active', async () => {
    const openApiPath = path.resolve(process.cwd(), '../backend/openapi/journal-baseline.openapi.json')
    const openApi = JSON.parse(await readFile(openApiPath, 'utf8')) as {
        components: { schemas: Record<string, { properties?: Record<string, { maxLength?: number; anyOf?: Array<{ type?: string; maxLength?: number }> }> }> }
    }

    assert.equal(typeSyncProofs.length, 24)
    assert.equal(negativeTypeSyncProofs.length, 4)
    assert.equal(
        OPENAPI_STRING_MAX_LENGTHS.ResearchExecutionCheckCreate.subject_label,
        openApi.components.schemas.ResearchExecutionCheckCreate.properties?.subject_label?.maxLength,
    )
    assert.equal(
        OPENAPI_STRING_MAX_LENGTHS.PositionResearchLinkCreate.brief_id,
        openApi.components.schemas.PositionResearchLinkCreate.properties?.brief_id?.maxLength,
    )
    assert.equal(
        OPENAPI_STRING_MAX_LENGTHS.ImpulseCreate.symbol,
        openApi.components.schemas.ImpulseCreate.properties?.symbol?.maxLength,
    )
    assert.equal(
        OPENAPI_STRING_MAX_LENGTHS.ValuationRevision.reason,
        openApi.components.schemas.ValuationRevision.properties?.reason?.maxLength,
    )
})
