import { JOURNAL_BETA_RELEASE_CONTRACT } from '../generated/release-contract.ts'

const rawBase = process.env.NEXT_PUBLIC_API_URL || 'http://localhost:8000'
export const API_BASE = rawBase.replace(/\/api$/, '')

export class ApiRequestError extends Error {
    readonly status: number
    readonly code?: string
    readonly positionPublicId?: string

    constructor(status: number, message: string, code?: string, positionPublicId?: string) {
        super(message)
        this.name = 'ApiRequestError'
        this.status = status
        this.code = code
        this.positionPublicId = positionPublicId
    }
}

export function isAuthenticationApiError(error: unknown): boolean {
    return error instanceof ApiRequestError && (error.status === 401 || error.status === 403)
}

const LOCALIZED_API_ERROR_MESSAGES: Readonly<Record<string, string>> = {
    [JOURNAL_BETA_RELEASE_CONTRACT.lifecycle.same_side_open_conflict.code]: '同一账户中已存在相同标的和方向的未平仓仓位，请加仓到已有仓位。',
    ACCOUNT_ARCHIVED: '该账户已归档，不能继续导入。',
    ACCOUNTING_RECONCILIATION_REQUIRED: '该账户需要先完成账务对账。',
    DUPLICATE_IMPORT_ROW_SELECTION: '同一行不能重复选择。',
    GENERIC_BOOTSTRAP_NOT_ELIGIBLE: '该账户已有交易或非期初资金记录，不能执行首次通用导入。',
    IDEMPOTENCY_KEY_REUSED: '本次重试内容与原确认请求不一致。',
    IDEMPOTENCY_REQUEST_IN_PROGRESS: '导入确认正在处理，请稍后重试。',
    IMPORT_LIFECYCLE_CLOSE_QUANTITY_MISMATCH: '平仓数量必须等于该生命周期的剩余数量。',
    IMPORT_LIFECYCLE_OPEN_CONFLICT: '选中行在尚未平仓时再次开仓。',
    IMPORT_LIFECYCLE_ORPHAN_EVENT: '选中行缺少前置开仓记录。',
    IMPORT_LIFECYCLE_OVER_REDUCE: '减仓数量必须小于剩余持仓数量。',
    IMPORT_ROW_ALREADY_APPLIED: '选中行已经写入，不能重复导入。',
    IMPORT_ROW_INVALID: '选中行包含校验错误。',
    IMPORT_ROW_NOT_FOUND: '选中行不属于当前导入会话。',
    IMPORT_SESSION_ALREADY_CONSUMED: '该导入会话已经确认，不能再次消费。',
    IMPORT_SESSION_EXPIRED: '导入预览已过期，请重新上传文件。',
    IMPORT_SESSION_STATE_CONFLICT: '导入会话状态已变化，请刷新后重试。',
    STALE_IMPORT_PREVIEW: '预览内容已变化，请重新上传文件。',
}

const VALIDATION_LOC_PREFIXES = new Set(['body', 'query', 'path', 'header', 'cookie'])

function extractValidationFieldPath(loc: unknown): string | null {
    if (!Array.isArray(loc)) return null
    const segments = loc
        .map((part) => (
            typeof part === 'number'
                ? String(part)
                : typeof part === 'string'
                    ? part.trim()
                    : ''
        ))
        .filter(Boolean)
    if (segments.length > 0 && VALIDATION_LOC_PREFIXES.has(segments[0])) {
        segments.shift()
    }
    return segments.length > 0 ? segments.join('.') : null
}

function describeValidationReason(item: { msg?: unknown; type?: unknown }): string | null {
    const rawMsg = typeof item.msg === 'string' ? item.msg.trim() : ''
    const rawType = typeof item.type === 'string' ? item.type.trim() : ''
    if (rawType === 'missing' || rawMsg === 'Field required') {
        return '缺少必填字段'
    }
    if (rawMsg && rawMsg !== 'Invalid request value') {
        return rawMsg
    }
    if (rawType === 'string_too_long') return '内容超出长度限制'
    if (rawType === 'string_too_short') return '内容不能为空或长度不足'
    if (rawType === 'extra_forbidden') return '包含不支持的字段'
    if (
        rawType === 'greater_than'
        || rawType === 'greater_than_equal'
        || rawType === 'less_than'
        || rawType === 'less_than_equal'
    ) {
        return '数值超出允许范围'
    }
    if (
        rawType === 'decimal_parsing'
        || rawType === 'decimal_type'
        || rawType === 'int_parsing'
        || rawType === 'int_from_float'
    ) {
        return '数字格式无效'
    }
    if (
        rawType === 'datetime_parsing'
        || rawType === 'datetime_from_date_parsing'
        || rawType === 'date_parsing'
        || rawType === 'date_from_datetime_parsing'
    ) {
        return '日期或时间格式无效'
    }
    if (rawMsg === 'Invalid request value' || rawType) {
        return '参数校验失败'
    }
    return null
}

function formatValidationErrorArray(detail: unknown[]): string | null {
    const entries: Array<{ reason: string; field: string | null }> = []
    for (const rawItem of detail) {
        if (!rawItem || typeof rawItem !== 'object') continue
        const item = rawItem as { msg?: unknown; type?: unknown; loc?: unknown }
        const reason = describeValidationReason(item)
        if (!reason) continue
        entries.push({ reason, field: extractValidationFieldPath(item.loc) })
    }
    if (entries.length === 0) return null

    const grouped: Array<{ reason: string; fields: string[] }> = []
    for (const entry of entries) {
        const existing = grouped.find((group) => group.reason === entry.reason)
        if (existing) {
            if (entry.field && !existing.fields.includes(entry.field)) {
                existing.fields.push(entry.field)
            }
        } else {
            grouped.push({
                reason: entry.reason,
                fields: entry.field ? [entry.field] : [],
            })
        }
    }

    return grouped
        .slice(0, 3)
        .map(({ reason, fields }) => {
            if (fields.length === 0) return reason
            const displayed = fields.length > 4
                ? `${fields.slice(0, 4).join('、')} 等 ${fields.length} 项`
                : fields.join('、')
            return `${reason}（${displayed}）`
        })
        .join('；')
}

export function resolveApiError(payload: unknown, status: number): {
    message: string
    code?: string
    positionPublicId?: string
} {
    if (!payload || typeof payload !== 'object') {
        return { message: `HTTP ${status}` }
    }

    const detail = (payload as { detail?: unknown }).detail
    if (typeof detail === 'string' && detail.trim()) {
        return { message: detail }
    }
    if (detail && typeof detail === 'object' && !Array.isArray(detail)) {
        const structuredDetail = detail as Record<string, unknown>
        const code = typeof structuredDetail.code === 'string' && structuredDetail.code.trim()
            ? structuredDetail.code.trim()
            : undefined
        const positionReferenceField = (
            JOURNAL_BETA_RELEASE_CONTRACT.lifecycle.same_side_open_conflict.position_reference_field
        )
        const rawPositionPublicId = structuredDetail[positionReferenceField]
        const positionPublicId = (
            typeof rawPositionPublicId === 'string'
            && rawPositionPublicId.trim()
        ) ? rawPositionPublicId.trim() : undefined
        const localizedMessage = code ? LOCALIZED_API_ERROR_MESSAGES[code] : undefined
        if (localizedMessage) return { message: localizedMessage, code, positionPublicId }

        const message = typeof structuredDetail.message === 'string' && structuredDetail.message.trim()
            ? structuredDetail.message.trim()
            : undefined
        if (message) return { message, code, positionPublicId }
        if (code) return { message: code, code, positionPublicId }
    }
    if (Array.isArray(detail)) {
        const formatted = formatValidationErrorArray(detail)
        if (formatted) return { message: formatted }
    }

    return { message: `HTTP ${status}` }
}

export async function fetchAPI<T = any>(
    endpoint: string,
    options: RequestInit = {},
    token?: string,
): Promise<T> {
    const headers: HeadersInit = {
        'Content-Type': 'application/json',
        ...options.headers,
    }

    if (token) {
        (headers as Record<string, string>).Authorization = `Bearer ${token}`
    }

    const path = endpoint.startsWith('/api') ? endpoint : `/api${endpoint}`
    const response = await fetch(`${API_BASE}${path}`, {
        ...options,
        headers,
    })

    if (!response.ok) {
        const errorPayload = await response.json().catch(() => null)
        const error = resolveApiError(errorPayload, response.status)
        throw new ApiRequestError(
            response.status,
            error.message,
            error.code,
            error.positionPublicId,
        )
    }

    if (response.status === 204) {
        return null as T
    }

    return response.json() as Promise<T>
}
