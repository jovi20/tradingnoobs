import { fetchAPI } from './core.ts'

export type ValuationCurrency = 'USD' | 'HKD' | 'USDT'
export interface AccountValuation {
    public_id: string
    account_public_id: string
    amount: string
    currency: ValuationCurrency
    as_of: string
    source: 'MANUAL'
    note: string
    revision_of: string | null
    revision_reason: string
    superseded_by: string | null
    recorded_at: string
}
export interface ValuationAccount {
    public_id: string
    name: string
    broker: string
    latest: AccountValuation | null
    stale: boolean
}
export interface ValuationOverview {
    generated_at: string
    stale_after_days: number
    accounts: ValuationAccount[]
    subtotals: { currency: ValuationCurrency; amount: string; account_count: number; oldest_as_of: string; newest_as_of: string }[]
    missing_account_count: number
    stale_account_count: number
}
export interface ValuationCreateInput {
    amount: string
    currency: ValuationCurrency
    as_of: string
    note: string
}
export interface ValuationRevisionInput extends ValuationCreateInput {
    reason: string
}
export type ValuationInput = ValuationCreateInput | ValuationRevisionInput
export const accountValuationsAPI = {
    overview: (token: string) => fetchAPI<ValuationOverview>('/account-valuations', {}, token),
    history: (accountId: string, token: string) => fetchAPI<AccountValuation[]>(`/account-valuations/accounts/${encodeURIComponent(accountId)}`, {}, token),
    save: (accountId: string, originalId: string | undefined, data: ValuationInput, key: string, token: string) => fetchAPI<AccountValuation>(
        originalId ? `/account-valuations/${encodeURIComponent(originalId)}/revisions` : `/account-valuations/accounts/${encodeURIComponent(accountId)}`,
        { method: 'POST', headers: { 'Idempotency-Key': key }, body: JSON.stringify(data) }, token),
    export: (token: string) => fetchAPI<{ format: string; snapshots: AccountValuation[]; snapshot_count: number; sha256: string }>('/account-valuations/export', {}, token),
}
