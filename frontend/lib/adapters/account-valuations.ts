import type { ValuationOverview } from '../api/account-valuations.ts'

// Keep decimal strings exact, including values larger than Number's safe precision.
export function formatValuationAmount(value: string): string {
    const [integer, fraction = ''] = value.split('.')
    const trimmed = fraction.replace(/0+$/, '')
    return `${integer.replace(/\B(?=(\d{3})+(?!\d))/g, ',')}.${trimmed.padEnd(2, '0')}`
}
export { journalTimeInput as valuationTimeInput } from '../journal-time.ts'
export function valuationTimeLabel(iso: string, timeZone: string): string {
    return new Intl.DateTimeFormat('zh-CN', { timeZone, dateStyle: 'short', timeStyle: 'short' }).format(new Date(iso))
}
export function valuationCoverage(data: ValuationOverview): string {
    return `已记录 ${data.accounts.length - data.missing_account_count} / ${data.accounts.length} 个启用账户`
}
