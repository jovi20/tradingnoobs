import { readFileSync } from 'node:fs'
import path from 'node:path'
import { fileURLToPath } from 'node:url'

const moduleDir = path.dirname(fileURLToPath(import.meta.url))
export const DEFAULT_OPENAPI_SPEC_PATH = path.resolve(
    moduleDir,
    '../../../backend/openapi/journal-baseline.openapi.json',
)

const DATE_RE = /^(\d{4})-(\d{2})-(\d{2})$/
const DATETIME_RE =
    /^(\d{4})-(\d{2})-(\d{2})[T ](\d{2}):(\d{2})(?::(\d{2})(?:\.(\d{1,9}))?)?(?:([Zz])|([+-])(\d{2}):?(\d{2}))?$/
const EMAIL_RE = /^[^\s@]+@[^\s@]+\.[^\s@]+$/
const INTEGER_STRING_RE = /^[+-]?\d+$/
const NUMBER_STRING_RE = /^[+-]?(?:\d+\.?\d*|\.\d+)(?:[eE][+-]?\d+)?$/

function isPlainObject(value) {
    return value !== null && typeof value === 'object' && !Array.isArray(value)
}

function isValidCalendarDate(year, month, day) {
    if (month < 1 || month > 12 || day < 1 || day > 31) return false
    const date = new Date(Date.UTC(year, month - 1, day))
    return (
        date.getUTCFullYear() === year
        && date.getUTCMonth() + 1 === month
        && date.getUTCDate() === day
    )
}

function isValidDateString(value) {
    const match = DATE_RE.exec(value)
    if (!match) return false
    return isValidCalendarDate(Number(match[1]), Number(match[2]), Number(match[3]))
}

function isValidDateTimeString(value) {
    const match = DATETIME_RE.exec(value)
    if (!match) return false
    const year = Number(match[1])
    const month = Number(match[2])
    const day = Number(match[3])
    const hour = Number(match[4])
    const minute = Number(match[5])
    const second = match[6] !== undefined ? Number(match[6]) : 0
    if (!isValidCalendarDate(year, month, day)) return false
    if (hour > 23 || minute > 59 || second > 59) return false
    if (match[9] !== undefined) {
        const tzHour = Number(match[10])
        const tzMinute = Number(match[11])
        if (tzHour > 23 || tzMinute > 59) return false
    }
    return true
}

function escapeRegex(text) {
    return text.replace(/[.*+?^${}()|[\]\\]/g, '\\$&')
}

function compilePathTemplate(template) {
    const paramNames = []
    let staticSegments = 0
    const segments = template.split('/').filter(Boolean)
    const patternParts = segments.map((segment) => {
        const match = /^\{([^}]+)\}$/.exec(segment)
        if (match) {
            paramNames.push(match[1])
            return '([^/]+)'
        }
        staticSegments += 1
        return escapeRegex(segment)
    })
    return {
        template,
        paramNames,
        staticSegments,
        segmentCount: segments.length,
        regex: new RegExp(`^/${patternParts.join('/')}$`),
    }
}

function normalizePathname(rawPath) {
    if (typeof rawPath !== 'string' || rawPath.length === 0) return ''
    let pathname = rawPath
    if (/^https?:\/\//i.test(pathname)) {
        pathname = new URL(pathname).pathname
    } else {
        const queryIdx = pathname.indexOf('?')
        if (queryIdx !== -1) pathname = pathname.slice(0, queryIdx)
        const hashIdx = pathname.indexOf('#')
        if (hashIdx !== -1) pathname = pathname.slice(0, hashIdx)
    }
    if (!pathname.startsWith('/')) pathname = `/${pathname}`
    if (pathname.length > 1 && pathname.endsWith('/')) {
        pathname = pathname.slice(0, -1)
    }
    return pathname
}

function extractQueryParams(rawPath, explicitQuery) {
    const result = new Map()
    if (typeof rawPath === 'string') {
        if (/^https?:\/\//i.test(rawPath)) {
            const url = new URL(rawPath)
            for (const [key, value] of url.searchParams.entries()) {
                if (!result.has(key)) result.set(key, [])
                result.get(key).push(value)
            }
        } else {
            const queryIdx = rawPath.indexOf('?')
            if (queryIdx !== -1) {
                const rawQuery = rawPath.slice(queryIdx + 1).split('#')[0]
                const search = new URLSearchParams(rawQuery)
                for (const [key, value] of search.entries()) {
                    if (!result.has(key)) result.set(key, [])
                    result.get(key).push(value)
                }
            }
        }
    }

    if (explicitQuery instanceof URLSearchParams) {
        for (const [key, value] of explicitQuery.entries()) {
            if (!result.has(key)) result.set(key, [])
            result.get(key).push(value)
        }
    } else if (isPlainObject(explicitQuery)) {
        for (const [key, rawValue] of Object.entries(explicitQuery)) {
            if (rawValue === undefined || rawValue === null) continue
            const values = Array.isArray(rawValue) ? rawValue.map(String) : [String(rawValue)]
            result.set(key, values)
        }
    }
    return result
}

function normalizeHeaders(headers) {
    const map = new Map()
    if (!headers) return map
    if (typeof headers.forEach === 'function' && typeof headers.get === 'function') {
        headers.forEach((value, key) => {
            map.set(String(key).toLowerCase(), String(value))
        })
        return map
    }
    if (isPlainObject(headers)) {
        for (const [key, value] of Object.entries(headers)) {
            if (value === undefined || value === null) continue
            map.set(String(key).toLowerCase(), String(value))
        }
    }
    return map
}

function describeJsType(value) {
    if (value === null) return 'null'
    if (Array.isArray(value)) return 'array'
    return typeof value
}

function resolveSchemaRef(doc, schema) {
    if (!schema || typeof schema !== 'object') return schema
    let current = schema
    const seen = new Set()
    while (current && typeof current.$ref === 'string') {
        if (seen.has(current.$ref)) break
        seen.add(current.$ref)
        const prefix = '#/components/schemas/'
        if (!current.$ref.startsWith(prefix)) {
            throw new Error(`Unsupported OpenAPI $ref: ${current.$ref}`)
        }
        const refName = current.$ref.slice(prefix.length)
        const target = doc.components?.schemas?.[refName]
        if (!target) {
            throw new Error(`Unresolved OpenAPI $ref: ${current.$ref}`)
        }
        current = target
    }
    return current
}

function matchesSingleType(value, expectedType) {
    switch (expectedType) {
        case 'null':
            return value === null
        case 'string':
            return typeof value === 'string'
        case 'boolean':
            return typeof value === 'boolean'
        case 'integer':
            return typeof value === 'number' && Number.isInteger(value)
        case 'number':
            return typeof value === 'number' && Number.isFinite(value)
        case 'array':
            return Array.isArray(value)
        case 'object':
            return isPlainObject(value)
        default:
            return true
    }
}

function typeMismatchCode(expectedType) {
    switch (expectedType) {
        case 'string':
            return 'string_type'
        case 'integer':
            return 'int_type'
        case 'number':
            return 'float_type'
        case 'boolean':
            return 'bool_type'
        case 'array':
            return 'list_type'
        case 'object':
            return 'dict_type'
        default:
            return 'type_error'
    }
}

function isNullSchema(doc, branch) {
    const resolved = resolveSchemaRef(doc, branch)
    return Boolean(resolved && resolved.type === 'null')
}

function pickBestUnionErrors(doc, value, branches, branchResults, loc) {
    const nonNullBranches = branches
        .map((branch, index) => ({
            branch: resolveSchemaRef(doc, branch),
            errors: branchResults[index],
        }))
        .filter((item) => !isNullSchema(doc, item.branch))

    if (value === null) {
        const expectedTypes = nonNullBranches
            .map((item) => item.branch?.type || item.branch?.title || 'non-null')
            .filter(Boolean)
        return [
            {
                loc,
                type: expectedTypes.length === 1 ? typeMismatchCode(expectedTypes[0]) : 'type_error',
                msg: `Null value is not allowed (expected ${expectedTypes.join(' | ') || 'non-null'})`,
            },
        ]
    }

    const matchingTypeBranch = nonNullBranches.find(
        (item) => item.branch?.type && matchesSingleType(value, item.branch.type),
    )
    if (matchingTypeBranch) {
        return matchingTypeBranch.errors
    }

    const shallowest = nonNullBranches.sort((a, b) => a.errors.length - b.errors.length)[0]
    if (shallowest) {
        return shallowest.errors
    }

    return [
        {
            loc,
            type: 'union_mismatch',
            msg: `Value of type ${describeJsType(value)} did not match any allowed schema branch`,
        },
    ]
}

function validateValueAgainstSchema(doc, rawSchema, value, loc) {
    const schema = resolveSchemaRef(doc, rawSchema)
    if (!schema || typeof schema !== 'object') return []

    if (Array.isArray(schema.anyOf) && schema.anyOf.length > 0) {
        const branchResults = schema.anyOf.map((branch) =>
            validateValueAgainstSchema(doc, branch, value, loc),
        )
        if (branchResults.some((errors) => errors.length === 0)) {
            return []
        }
        return pickBestUnionErrors(doc, value, schema.anyOf, branchResults, loc)
    }

    if (Array.isArray(schema.oneOf) && schema.oneOf.length > 0) {
        const branchResults = schema.oneOf.map((branch) =>
            validateValueAgainstSchema(doc, branch, value, loc),
        )
        const matchedCount = branchResults.filter((errors) => errors.length === 0).length
        if (matchedCount === 1) {
            return []
        }
        if (matchedCount > 1) {
            return [
                {
                    loc,
                    type: 'one_of_multiple_matches',
                    msg: `Value matched ${matchedCount} oneOf branches; expected exactly 1`,
                },
            ]
        }
        return pickBestUnionErrors(doc, value, schema.oneOf, branchResults, loc)
    }

    if (Array.isArray(schema.allOf) && schema.allOf.length > 0) {
        const allErrors = []
        for (const branch of schema.allOf) {
            allErrors.push(...validateValueAgainstSchema(doc, branch, value, loc))
        }
        return allErrors
    }

    if (Object.prototype.hasOwnProperty.call(schema, 'const')) {
        if (value !== schema.const) {
            return [
                {
                    loc,
                    type: 'literal_error',
                    msg: `Input should be ${JSON.stringify(schema.const)}`,
                },
            ]
        }
        return []
    }

    if (Array.isArray(schema.enum)) {
        if (!schema.enum.includes(value)) {
            return [
                {
                    loc,
                    type: 'enum',
                    msg: `Input should be one of ${schema.enum.map((item) => JSON.stringify(item)).join(', ')}`,
                },
            ]
        }
    }

    if (schema.type !== undefined) {
        const allowedTypes = Array.isArray(schema.type) ? schema.type : [schema.type]
        if (!allowedTypes.some((typeName) => matchesSingleType(value, typeName))) {
            const expectedLabel = allowedTypes.join(' | ')
            return [
                {
                    loc,
                    type: allowedTypes.length === 1 ? typeMismatchCode(allowedTypes[0]) : 'type_error',
                    msg: `Input should be a valid ${expectedLabel}, got ${describeJsType(value)}`,
                },
            ]
        }
    }

    const errors = []

    if (typeof value === 'string') {
        const charLength = Array.from(value).length
        if (typeof schema.minLength === 'number' && charLength < schema.minLength) {
            errors.push({
                loc,
                type: 'string_too_short',
                msg: `String should have at least ${schema.minLength} characters (got ${charLength})`,
            })
        }
        if (typeof schema.maxLength === 'number' && charLength > schema.maxLength) {
            errors.push({
                loc,
                type: 'string_too_long',
                msg: `String should have at most ${schema.maxLength} characters (got ${charLength})`,
            })
        }
        if (typeof schema.pattern === 'string') {
            const regex = new RegExp(schema.pattern)
            if (!regex.test(value)) {
                errors.push({
                    loc,
                    type: 'string_pattern_mismatch',
                    msg: `String should match pattern '${schema.pattern}'`,
                })
            }
        }
        if (schema.format === 'date' && !isValidDateString(value)) {
            errors.push({
                loc,
                type: 'date_parsing',
                msg: `Input should be a valid YYYY-MM-DD date (got ${JSON.stringify(value)})`,
            })
        } else if (schema.format === 'date-time' && !isValidDateTimeString(value)) {
            errors.push({
                loc,
                type: 'datetime_parsing',
                msg: `Input should be a valid ISO-8601 date-time (got ${JSON.stringify(value)})`,
            })
        } else if (schema.format === 'email' && !EMAIL_RE.test(value)) {
            errors.push({
                loc,
                type: 'value_error',
                msg: `Input should be a valid email address (got ${JSON.stringify(value)})`,
            })
        }
        return errors
    }

    if (typeof value === 'number') {
        if (typeof schema.minimum === 'number' && value < schema.minimum) {
            errors.push({
                loc,
                type: 'greater_than_equal',
                msg: `Input should be greater than or equal to ${schema.minimum}`,
            })
        }
        if (typeof schema.maximum === 'number' && value > schema.maximum) {
            errors.push({
                loc,
                type: 'less_than_equal',
                msg: `Input should be less than or equal to ${schema.maximum}`,
            })
        }
        if (typeof schema.exclusiveMinimum === 'number' && value <= schema.exclusiveMinimum) {
            errors.push({
                loc,
                type: 'greater_than',
                msg: `Input should be greater than ${schema.exclusiveMinimum}`,
            })
        }
        if (typeof schema.exclusiveMaximum === 'number' && value >= schema.exclusiveMaximum) {
            errors.push({
                loc,
                type: 'less_than',
                msg: `Input should be less than ${schema.exclusiveMaximum}`,
            })
        }
        return errors
    }

    if (Array.isArray(value)) {
        if (typeof schema.minItems === 'number' && value.length < schema.minItems) {
            errors.push({
                loc,
                type: 'too_short',
                msg: `List should have at least ${schema.minItems} items`,
            })
        }
        if (typeof schema.maxItems === 'number' && value.length > schema.maxItems) {
            errors.push({
                loc,
                type: 'too_long',
                msg: `List should have at most ${schema.maxItems} items`,
            })
        }
        if (schema.items) {
            for (let index = 0; index < value.length; index += 1) {
                errors.push(
                    ...validateValueAgainstSchema(doc, schema.items, value[index], [...loc, index]),
                )
            }
        }
        return errors
    }

    if (isPlainObject(value)) {
        const requiredFields = Array.isArray(schema.required) ? schema.required : []
        for (const field of requiredFields) {
            if (!Object.prototype.hasOwnProperty.call(value, field) || value[field] === undefined) {
                errors.push({
                    loc: [...loc, field],
                    type: 'missing',
                    msg: 'Field required',
                })
            }
        }

        const properties = isPlainObject(schema.properties) ? schema.properties : null
        for (const [key, propValue] of Object.entries(value)) {
            if (propValue === undefined) continue
            if (properties && Object.prototype.hasOwnProperty.call(properties, key)) {
                errors.push(
                    ...validateValueAgainstSchema(doc, properties[key], propValue, [...loc, key]),
                )
            } else if (schema.additionalProperties === false) {
                errors.push({
                    loc: [...loc, key],
                    type: 'extra_forbidden',
                    msg: 'Extra inputs are not permitted',
                })
            } else if (isPlainObject(schema.additionalProperties)) {
                errors.push(
                    ...validateValueAgainstSchema(
                        doc,
                        schema.additionalProperties,
                        propValue,
                        [...loc, key],
                    ),
                )
            }
        }
        return errors
    }

    return errors
}

function collectPrimitiveTypes(doc, rawSchema, types = new Set()) {
    const schema = resolveSchemaRef(doc, rawSchema)
    if (!schema || typeof schema !== 'object') return types
    if (typeof schema.type === 'string') types.add(schema.type)
    if (Array.isArray(schema.type)) {
        for (const item of schema.type) types.add(item)
    }
    for (const combinator of ['anyOf', 'oneOf', 'allOf']) {
        if (Array.isArray(schema[combinator])) {
            for (const branch of schema[combinator]) {
                collectPrimitiveTypes(doc, branch, types)
            }
        }
    }
    return types
}

function coerceParameterValue(doc, rawSchema, rawValues) {
    const types = collectPrimitiveTypes(doc, rawSchema)
    if (types.has('array')) {
        const schema = resolveSchemaRef(doc, rawSchema)
        return rawValues.map((item) => coerceScalarParam(doc, schema?.items, item))
    }
    const single = rawValues[rawValues.length - 1]
    return coerceScalarParam(doc, rawSchema, single)
}

function coerceScalarParam(doc, rawSchema, rawValue) {
    const types = collectPrimitiveTypes(doc, rawSchema)
    if (types.has('string')) return rawValue
    if (types.has('boolean')) {
        const lower = rawValue.toLowerCase()
        if (lower === 'true' || lower === '1') return true
        if (lower === 'false' || lower === '0') return false
        return rawValue
    }
    if (types.has('integer')) {
        if (INTEGER_STRING_RE.test(rawValue.trim())) {
            const parsed = Number(rawValue.trim())
            if (Number.isSafeInteger(parsed)) return parsed
        }
        return rawValue
    }
    if (types.has('number')) {
        if (NUMBER_STRING_RE.test(rawValue.trim())) {
            const parsed = Number(rawValue.trim())
            if (Number.isFinite(parsed)) return parsed
        }
        return rawValue
    }
    return rawValue
}

function matchesAllowList(pathname, allowUnmatchedPaths) {
    if (!Array.isArray(allowUnmatchedPaths)) return false
    return allowUnmatchedPaths.some((entry) => {
        if (typeof entry === 'string') return pathname === entry
        if (entry instanceof RegExp) return entry.test(pathname)
        return false
    })
}

function resolvePathAlias(method, pathname, pathAliases) {
    if (!Array.isArray(pathAliases)) return pathname
    for (const alias of pathAliases) {
        if (!alias) continue
        if (alias.method && alias.method.toUpperCase() !== method) continue
        if (typeof alias.match === 'string' && pathname === alias.match) {
            return alias.target
        }
        if (alias.match instanceof RegExp && alias.match.test(pathname)) {
            return pathname.replace(alias.match, alias.target)
        }
    }
    return pathname
}

export function formatOpenApiValidationFailure(result) {
    const header = `OpenAPI request validation failed for ${result.method} ${result.path}`
    const opLine = result.matchedOperation ? ` (matched ${result.matchedOperation})` : ''
    const detailLines = result.errors.map((err) => {
        const locStr = Array.isArray(err.loc) && err.loc.length > 0 ? err.loc.join('.') : '<root>'
        return `  - [${err.type}] ${locStr}: ${err.msg}`
    })
    return `${header}${opLine}:\n${detailLines.join('\n')}`
}

export function createOpenApiRequestValidator(specPath = DEFAULT_OPENAPI_SPEC_PATH) {
    const doc = JSON.parse(readFileSync(specPath, 'utf8'))
    const paths = doc.paths ?? {}

    const staticPaths = new Map()
    const templatedPaths = []

    for (const [template, pathItem] of Object.entries(paths)) {
        if (template.includes('{')) {
            templatedPaths.push({
                ...compilePathTemplate(template),
                pathItem,
            })
        } else {
            staticPaths.set(template, { template, pathItem })
        }
    }

    templatedPaths.sort((a, b) => {
        if (b.staticSegments !== a.staticSegments) return b.staticSegments - a.staticSegments
        if (b.segmentCount !== a.segmentCount) return b.segmentCount - a.segmentCount
        return a.template.localeCompare(b.template)
    })

    function findOperation(method, pathname) {
        const lowerMethod = method.toLowerCase()
        const exact = staticPaths.get(pathname)
        if (exact && exact.pathItem?.[lowerMethod]) {
            return {
                template: exact.template,
                pathItem: exact.pathItem,
                operation: exact.pathItem[lowerMethod],
                pathParams: {},
            }
        }
        for (const candidate of templatedPaths) {
            const match = candidate.regex.exec(pathname)
            if (!match) continue
            if (!candidate.pathItem?.[lowerMethod]) continue
            const pathParams = {}
            for (let i = 0; i < candidate.paramNames.length; i += 1) {
                pathParams[candidate.paramNames[i]] = decodeURIComponent(match[i + 1])
            }
            return {
                template: candidate.template,
                pathItem: candidate.pathItem,
                operation: candidate.pathItem[lowerMethod],
                pathParams,
            }
        }
        return null
    }

    function validateRequest(input) {
        const method = String(input.method || 'GET').toUpperCase()
        const originalPathname = normalizePathname(input.path)
        const resolvedPathname = resolvePathAlias(method, originalPathname, input.pathAliases)
        const matched = findOperation(method, resolvedPathname)

        if (!matched) {
            if (matchesAllowList(originalPathname, input.allowUnmatchedPaths)) {
                return {
                    ok: true,
                    matched: false,
                    skipped: true,
                    method,
                    path: originalPathname,
                    matchedOperation: null,
                    errors: [],
                }
            }
            return {
                ok: false,
                matched: false,
                skipped: false,
                method,
                path: originalPathname,
                matchedOperation: null,
                errors: [
                    {
                        loc: ['path'],
                        type: 'operation_not_found',
                        msg: `No OpenAPI operation matches ${method} ${originalPathname}`,
                    },
                ],
            }
        }

        const errors = []
        const matchedOperation = `${method} ${matched.template}`

        const combinedParams = [
            ...(Array.isArray(matched.pathItem.parameters) ? matched.pathItem.parameters : []),
            ...(Array.isArray(matched.operation.parameters) ? matched.operation.parameters : []),
        ]

        const headerMap = normalizeHeaders(input.headers)
        const queryMap = extractQueryParams(input.path, input.query)

        for (const param of combinedParams) {
            if (!param || typeof param !== 'object') continue
            if (param.in === 'header') {
                const value = headerMap.get(String(param.name).toLowerCase())
                if (value === undefined) {
                    if (param.required) {
                        errors.push({
                            loc: ['header', param.name],
                            type: 'missing',
                            msg: 'Field required',
                        })
                    }
                    continue
                }
                if (param.schema) {
                    const coerced = coerceScalarParam(doc, param.schema, value)
                    errors.push(
                        ...validateValueAgainstSchema(doc, param.schema, coerced, ['header', param.name]),
                    )
                }
            } else if (param.in === 'query') {
                const values = queryMap.get(param.name)
                if (!values || values.length === 0) {
                    if (param.required) {
                        errors.push({
                            loc: ['query', param.name],
                            type: 'missing',
                            msg: 'Field required',
                        })
                    }
                    continue
                }
                if (param.schema) {
                    const coerced = coerceParameterValue(doc, param.schema, values)
                    errors.push(
                        ...validateValueAgainstSchema(doc, param.schema, coerced, ['query', param.name]),
                    )
                }
            }
        }

        const requestBody = matched.operation.requestBody
        const jsonBodySchema = requestBody?.content?.['application/json']?.schema
        if (jsonBodySchema) {
            const hasBody = Object.prototype.hasOwnProperty.call(input, 'body') && input.body !== undefined
            if (!hasBody) {
                if (requestBody.required) {
                    errors.push({
                        loc: ['body'],
                        type: 'missing',
                        msg: 'Request body is required',
                    })
                }
            } else {
                errors.push(
                    ...validateValueAgainstSchema(doc, jsonBodySchema, input.body, ['body']),
                )
            }
        }

        return {
            ok: errors.length === 0,
            matched: true,
            skipped: false,
            method,
            path: originalPathname,
            matchedOperation,
            errors,
        }
    }

    function assertValidRequest(input) {
        const result = validateRequest(input)
        if (!result.ok) {
            const error = new Error(formatOpenApiValidationFailure(result))
            error.validationResult = result
            throw error
        }
        return result
    }

    return {
        specPath,
        validateRequest,
        assertValidRequest,
        formatFailure: formatOpenApiValidationFailure,
    }
}

let defaultValidator = null

export function getDefaultOpenApiRequestValidator() {
    if (!defaultValidator) {
        defaultValidator = createOpenApiRequestValidator(DEFAULT_OPENAPI_SPEC_PATH)
    }
    return defaultValidator
}

export function validateOpenApiRequest(input) {
    return getDefaultOpenApiRequestValidator().validateRequest(input)
}

export function assertValidOpenApiRequest(input) {
    return getDefaultOpenApiRequestValidator().assertValidRequest(input)
}
