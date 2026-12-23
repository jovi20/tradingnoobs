import { mkdir, readFile, writeFile } from 'node:fs/promises'
import path from 'node:path'
import { fileURLToPath } from 'node:url'

const scriptDir = path.dirname(fileURLToPath(import.meta.url))
const frontendRoot = path.resolve(scriptDir, '..')
const openApiPath = path.resolve(frontendRoot, '../backend/openapi/journal-baseline.openapi.json')
const outputPath = path.resolve(frontendRoot, 'lib/generated/openapi-schema.ts')

const IDENTIFIER_RE = /^[A-Za-z_$][A-Za-z0-9_$]*$/
const HTTP_METHODS = ['delete', 'get', 'head', 'options', 'patch', 'post', 'put', 'trace']

function formatPropertyKey(key) {
    return IDENTIFIER_RE.test(key) ? key : JSON.stringify(key)
}

function formatLiteral(value) {
    if (typeof value === 'string') {
        return `'${value.replace(/\\/g, '\\\\').replace(/'/g, "\\'")}'`
    }
    return JSON.stringify(value)
}

function resolveRefName(ref) {
    const prefix = '#/components/schemas/'
    if (typeof ref === 'string' && ref.startsWith(prefix)) {
        return ref.slice(prefix.length)
    }
    throw new Error(`Unsupported $ref in OpenAPI schema: ${String(ref)}`)
}

function renderObjectProperties(schema, indentLevel) {
    const properties = schema.properties ?? {}
    const propNames = Object.keys(properties).sort()
    const required = new Set(Array.isArray(schema.required) ? schema.required : [])
    const indent = '    '.repeat(indentLevel)
    const innerIndent = '    '.repeat(indentLevel + 1)

    if (propNames.length === 0) {
        if (schema.additionalProperties && typeof schema.additionalProperties === 'object') {
            return `Record<string, ${renderSchemaType(schema.additionalProperties, indentLevel)}>`
        }
        if (schema.additionalProperties === false) {
            return 'Record<string, never>'
        }
        return 'Record<string, unknown>'
    }

    const lines = ['{']
    for (const propName of propNames) {
        const optional = required.has(propName) ? '' : '?'
        const rendered = renderSchemaType(properties[propName], indentLevel + 1)
        lines.push(`${innerIndent}${formatPropertyKey(propName)}${optional}: ${rendered}`)
    }
    lines.push(`${indent}}`)
    const objectLiteral = lines.join('\n')

    if (schema.additionalProperties === true) {
        return `(${objectLiteral} & Record<string, unknown>)`
    }
    if (schema.additionalProperties && typeof schema.additionalProperties === 'object') {
        return `(${objectLiteral} & Record<string, ${renderSchemaType(schema.additionalProperties, indentLevel)}>)`
    }
    return objectLiteral
}

function deduplicateTypes(types) {
    const seen = new Set()
    const unique = []
    for (const item of types) {
        if (!seen.has(item)) {
            seen.add(item)
            unique.push(item)
        }
    }
    return unique
}

function renderSchemaType(schema, indentLevel = 1) {
    if (!schema || typeof schema !== 'object') {
        return 'unknown'
    }

    if (typeof schema.$ref === 'string') {
        const refName = resolveRefName(schema.$ref)
        return `OpenAPISchemas[${formatLiteral(refName)}]`
    }

    if (Object.prototype.hasOwnProperty.call(schema, 'const')) {
        return formatLiteral(schema.const)
    }

    if (Array.isArray(schema.enum) && schema.enum.length > 0) {
        return deduplicateTypes(schema.enum.map((value) => formatLiteral(value))).join(' | ')
    }

    if (Array.isArray(schema.anyOf) && schema.anyOf.length > 0) {
        return deduplicateTypes(schema.anyOf.map((branch) => renderSchemaType(branch, indentLevel))).join(' | ')
    }

    if (Array.isArray(schema.oneOf) && schema.oneOf.length > 0) {
        return deduplicateTypes(schema.oneOf.map((branch) => renderSchemaType(branch, indentLevel))).join(' | ')
    }

    if (Array.isArray(schema.allOf) && schema.allOf.length > 0) {
        return deduplicateTypes(schema.allOf.map((branch) => renderSchemaType(branch, indentLevel))).join(' & ')
    }

    if (Array.isArray(schema.type)) {
        return deduplicateTypes(
            schema.type.map((typeName) => renderSchemaType({ ...schema, type: typeName }, indentLevel)),
        ).join(' | ')
    }

    switch (schema.type) {
        case 'string':
            return 'string'
        case 'integer':
        case 'number':
            return 'number'
        case 'boolean':
            return 'boolean'
        case 'null':
            return 'null'
        case 'array': {
            const itemType = schema.items ? renderSchemaType(schema.items, indentLevel) : 'unknown'
            return `Array<${itemType}>`
        }
        case 'object':
            return renderObjectProperties(schema, indentLevel)
        default:
            if (schema.properties || schema.additionalProperties !== undefined) {
                return renderObjectProperties(schema, indentLevel)
            }
            return 'unknown'
    }
}

function extractStringMaxLength(propSchema) {
    if (!propSchema || typeof propSchema !== 'object') {
        return undefined
    }
    if (typeof propSchema.maxLength === 'number') {
        return propSchema.maxLength
    }
    for (const combinator of ['anyOf', 'oneOf']) {
        const branches = propSchema[combinator]
        if (!Array.isArray(branches)) continue
        for (const branch of branches) {
            if (branch && typeof branch === 'object' && branch.type === 'string' && typeof branch.maxLength === 'number') {
                return branch.maxLength
            }
        }
    }
    return undefined
}

function collectStringMaxLengths(schemas) {
    const result = {}
    for (const schemaName of Object.keys(schemas).sort()) {
        const schema = schemas[schemaName]
        if (!schema || typeof schema !== 'object' || !schema.properties) continue
        const fieldLengths = {}
        for (const propName of Object.keys(schema.properties).sort()) {
            const maxLength = extractStringMaxLength(schema.properties[propName])
            if (typeof maxLength === 'number') {
                fieldLengths[propName] = maxLength
            }
        }
        if (Object.keys(fieldLengths).length > 0) {
            result[schemaName] = fieldLengths
        }
    }
    return result
}

function collectRequestBodies(paths) {
    const entries = []
    for (const routePath of Object.keys(paths).sort()) {
        const pathItem = paths[routePath]
        if (!pathItem || typeof pathItem !== 'object') continue
        for (const method of HTTP_METHODS) {
            const operation = pathItem[method]
            if (!operation || typeof operation !== 'object' || !operation.requestBody) continue
            const content = operation.requestBody.content
            if (!content || typeof content !== 'object') continue
            const mediaType = Object.prototype.hasOwnProperty.call(content, 'application/json')
                ? 'application/json'
                : Object.keys(content).sort()[0]
            const bodySchema = mediaType ? content[mediaType]?.schema : undefined
            if (!bodySchema) continue
            entries.push([`${method.toUpperCase()} ${routePath}`, bodySchema])
        }
    }
    return entries
}

function generateTypeScript(openApi) {
    const schemas = openApi.components?.schemas ?? {}
    const paths = openApi.paths ?? {}

    const lines = [
        '// Generated from backend/openapi/journal-baseline.openapi.json. Do not edit.',
        '// Regenerate with: npm run generate:openapi-types',
        '',
        'export interface OpenAPISchemas {',
    ]

    for (const schemaName of Object.keys(schemas).sort()) {
        const rendered = renderSchemaType(schemas[schemaName], 1)
        lines.push(`    ${formatPropertyKey(schemaName)}: ${rendered}`)
    }

    lines.push('}')
    lines.push('')
    lines.push('export interface OpenAPIRequestBodies {')

    for (const [operationKey, bodySchema] of collectRequestBodies(paths)) {
        const rendered = renderSchemaType(bodySchema, 1)
        lines.push(`    ${formatLiteral(operationKey)}: ${rendered}`)
    }

    lines.push('}')
    lines.push('')

    const maxLengths = collectStringMaxLengths(schemas)
    lines.push('export const OPENAPI_STRING_MAX_LENGTHS = {')
    for (const schemaName of Object.keys(maxLengths).sort()) {
        lines.push(`    ${formatPropertyKey(schemaName)}: {`)
        const fields = maxLengths[schemaName]
        for (const fieldName of Object.keys(fields).sort()) {
            lines.push(`        ${formatPropertyKey(fieldName)}: ${fields[fieldName]},`)
        }
        lines.push('    },')
    }
    lines.push('} as const')
    lines.push('')

    return lines.join('\n')
}

const openApi = JSON.parse(await readFile(openApiPath, 'utf8'))
const expected = generateTypeScript(openApi)

if (process.argv.includes('--check')) {
    const current = await readFile(outputPath, 'utf8').catch(() => '')
    if (current !== expected) {
        console.error('Generated OpenAPI schema types are stale. Run npm run generate:openapi-types.')
        process.exitCode = 1
    }
} else {
    await mkdir(path.dirname(outputPath), { recursive: true })
    await writeFile(outputPath, expected)
}
