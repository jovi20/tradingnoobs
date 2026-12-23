import path from 'node:path'
import { pathToFileURL } from 'node:url'
import { expect, type Route } from '@playwright/test'

import type {
    OpenApiPathAlias,
    OpenApiRequestValidationInput,
    OpenApiRequestValidationResult,
} from '../lib/testing/openapi-request-validator.mjs'

interface ValidatorModule {
    validateOpenApiRequest: (input: OpenApiRequestValidationInput) => OpenApiRequestValidationResult
    formatOpenApiValidationFailure: (result: OpenApiRequestValidationResult) => string
}

const WRITE_METHODS = new Set(['POST', 'PATCH', 'PUT'])
const validatorUrl = pathToFileURL(
    path.resolve(__dirname, '../lib/testing/openapi-request-validator.mjs'),
).href

let validatorPromise: Promise<ValidatorModule> | null = null

function loadValidator(): Promise<ValidatorModule> {
    if (!validatorPromise) {
        const dynamicImport = new Function('specifier', 'return import(specifier)') as (
            specifier: string,
        ) => Promise<ValidatorModule>
        validatorPromise = dynamicImport(validatorUrl)
    }
    return validatorPromise
}

export interface OpenApiGuardOptions {
    allowUnmatchedPaths?: Array<string | RegExp>
    pathAliases?: OpenApiPathAlias[]
    violations?: string[]
}

/**
 * Validates every Playwright mock API write request (POST/PATCH/PUT) against
 * backend/openapi/journal-baseline.openapi.json before the mock handler runs.
 * On mismatch, fulfills with HTTP 422 and fails the test immediately.
 */
export async function guardOpenApiWriteRequest(
    route: Route,
    url: URL,
    options: OpenApiGuardOptions = {},
): Promise<boolean> {
    const method = route.request().method().toUpperCase()
    if (!WRITE_METHODS.has(method)) return true

    let parsedBody: unknown = undefined
    const rawBody = route.request().postData()
    if (rawBody !== null && rawBody !== '') {
        try {
            parsedBody = route.request().postDataJSON()
        } catch {
            const failure = `OpenAPI request validation failed for ${method} ${url.pathname}: invalid JSON request body`
            options.violations?.push(failure)
            await route.fulfill({
                status: 422,
                contentType: 'application/json',
                body: JSON.stringify({
                    detail: [{ loc: ['body'], type: 'json_invalid', msg: 'Invalid JSON request body' }],
                }),
            })
            expect([], failure).toEqual([failure])
            return false
        }
    }

    const { validateOpenApiRequest, formatOpenApiValidationFailure } = await loadValidator()
    const result = validateOpenApiRequest({
        method,
        path: url.pathname,
        headers: route.request().headers(),
        query: url.searchParams,
        body: parsedBody,
        allowUnmatchedPaths: options.allowUnmatchedPaths,
        pathAliases: options.pathAliases,
    })

    if (!result.ok) {
        const message = formatOpenApiValidationFailure(result)
        options.violations?.push(message)
        await route.fulfill({
            status: 422,
            contentType: 'application/json',
            body: JSON.stringify({ detail: result.errors }),
        })
        expect(result.errors, message).toEqual([])
        return false
    }

    return true
}
