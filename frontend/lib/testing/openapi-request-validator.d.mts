export interface OpenApiValidationErrorItem {
    loc: Array<string | number>
    type: string
    msg: string
}

export interface OpenApiPathAlias {
    method?: string
    match: string | RegExp
    target: string
}

export interface OpenApiRequestValidationInput {
    method: string
    path: string
    body?: unknown
    headers?: Record<string, string | undefined> | Headers
    query?: Record<string, string | string[] | undefined> | URLSearchParams
    allowUnmatchedPaths?: Array<string | RegExp>
    pathAliases?: OpenApiPathAlias[]
}

export interface OpenApiRequestValidationResult {
    ok: boolean
    matched: boolean
    skipped: boolean
    method: string
    path: string
    matchedOperation: string | null
    errors: OpenApiValidationErrorItem[]
}

export interface OpenApiRequestValidator {
    specPath: string
    validateRequest: (input: OpenApiRequestValidationInput) => OpenApiRequestValidationResult
    assertValidRequest: (input: OpenApiRequestValidationInput) => OpenApiRequestValidationResult
    formatFailure: (result: OpenApiRequestValidationResult) => string
}

export declare const DEFAULT_OPENAPI_SPEC_PATH: string
export declare function formatOpenApiValidationFailure(result: OpenApiRequestValidationResult): string
export declare function createOpenApiRequestValidator(specPath?: string): OpenApiRequestValidator
export declare function getDefaultOpenApiRequestValidator(): OpenApiRequestValidator
export declare function validateOpenApiRequest(input: OpenApiRequestValidationInput): OpenApiRequestValidationResult
export declare function assertValidOpenApiRequest(input: OpenApiRequestValidationInput): OpenApiRequestValidationResult
