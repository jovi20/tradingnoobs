'use client'

import Link from 'next/link'
import { useRef, useState, type FormEvent } from 'react'
import { useQuery, useQueryClient } from '@tanstack/react-query'
import { useAuth } from '@/contexts/AuthContext'
import { Button } from '@/components/ui/Button'
import { Callout } from '@/components/ui/Callout'
import { LoadingState } from '@/components/ui/Spinner'
import { accountValuationsAPI, type AccountValuation, type ValuationAccount, type ValuationCurrency, type ValuationInput } from '@/lib/api/account-valuations'
import { formatValuationAmount, valuationCoverage, valuationTimeInput, valuationTimeLabel } from '@/lib/adapters/account-valuations'

const fieldClass = 'mt-1 block w-full min-w-0 rounded-md border border-line bg-canvas px-3 py-2 text-sm text-ink focus:border-line-strong focus:outline-none focus:ring-2 focus:ring-ink/20'

function SnapshotForm({ account, original, token, timeZone, onDone, onCancel }: {
    account: ValuationAccount; original?: AccountValuation; token: string; timeZone: string
    onDone: () => void; onCancel: () => void
}) {
    const [amount, setAmount] = useState(original?.amount ?? '')
    const [currency, setCurrency] = useState<ValuationCurrency>(original?.currency ?? account.latest?.currency ?? 'USD')
    const [asOf, setAsOf] = useState(() => valuationTimeInput(original?.as_of ?? new Date().toISOString(), timeZone))
    const [note, setNote] = useState(original?.note ?? '')
    const [reason, setReason] = useState('')
    const [error, setError] = useState('')
    const [busy, setBusy] = useState(false)
    const retry = useRef<{ payload: string; key: string } | null>(null)
    async function submit(event: FormEvent) {
        event.preventDefault()
        if (busy) return
        const trimmedReason = reason.trim()
        if (original && !trimmedReason) {
            setError('请填写修订原因')
            return
        }
        setBusy(true); setError('')
        const data: ValuationInput = original
            ? { amount: amount.trim(), currency, as_of: asOf, note, reason: trimmedReason }
            : { amount: amount.trim(), currency, as_of: asOf, note }
        const payload = JSON.stringify(data)
        if (retry.current?.payload !== payload) retry.current = { payload, key: crypto.randomUUID() }
        try {
            await accountValuationsAPI.save(account.public_id, original?.public_id, data, retry.current.key, token)
            onDone()
        } catch (error) {
            setError(error instanceof Error ? error.message : '保存失败，请重试')
        } finally { setBusy(false) }
    }
    return <form onSubmit={submit} className="space-y-4 rounded-lg border border-line-strong bg-panel p-5" aria-label={original ? '修订快照' : '记录净资产'}>
        <h2 className="text-lg font-semibold text-ink">{account.name} · {original ? '修订快照' : '记录净资产'}</h2>
        <p className="text-sm text-ink-muted">填写平台显示的账户净资产总额（含持仓与现金），不要再加一遍持仓金额。可以记录零或负净资产。</p>
        {original && <p className="text-sm text-ink-muted">原值 {formatValuationAmount(original.amount)} {original.currency} 将保留。</p>}
        <fieldset disabled={busy} className="grid min-w-0 gap-4 sm:grid-cols-2">
            <label className="min-w-0 text-sm text-ink">净资产金额<input autoFocus required inputMode="decimal" value={amount} onChange={e => setAmount(e.target.value)} className={`${fieldClass} tn-nums`} placeholder="例如 12500.50" /></label>
            <label className="text-sm text-ink">估值币种<select value={currency} onChange={e => setCurrency(e.target.value as ValuationCurrency)} className={fieldClass}><option>USD</option><option>HKD</option><option>USDT</option></select></label>
            <label className="min-w-0 text-sm text-ink sm:col-span-2">截至时间<input type="datetime-local" step="1" required value={asOf} onChange={e => setAsOf(e.target.value)} className={fieldClass} /><span className="mt-1 block text-xs text-ink-muted">按你的时区 {timeZone} 保存。</span></label>
            <label className="text-sm text-ink sm:col-span-2">估值说明（选填）<textarea maxLength={1000} value={note} onChange={e => setNote(e.target.value)} className={fieldClass} placeholder="例如：IBKR Net Liquidation；Binance 显示的 USD 估算" /></label>
            {original && <label className="text-sm text-ink sm:col-span-2">修订原因<input required maxLength={500} value={reason} onChange={e => setReason(e.target.value)} className={fieldClass} /></label>}
        </fieldset>
        {error && <Callout kind="error">{error}</Callout>}
        <div className="flex flex-wrap gap-2"><Button type="submit" loading={busy}>保存快照</Button><Button type="button" variant="ghost" disabled={busy} onClick={onCancel}>取消</Button></div>
    </form>
}

function SnapshotHistory({ account, token, timeZone, onRevise }: {
    account: ValuationAccount; token: string; timeZone: string; onRevise: (row: AccountValuation) => void
}) {
    const query = useQuery({ queryKey: ['account-valuations', token, account.public_id], queryFn: () => accountValuationsAPI.history(account.public_id, token) })
    return <div className="mt-4 space-y-3 border-t border-line pt-4" aria-label={`${account.name} 快照历史`}>
        {query.isPending && <p className="text-sm text-ink-muted">正在读取历史…</p>}
        {query.error && <Callout kind="error">{query.error.message}</Callout>}
        {query.data?.length === 0 && <p className="text-sm text-ink-muted">尚无快照。</p>}
        {query.data?.map(row => <div key={row.public_id} className="space-y-1 rounded-md bg-panel-subtle p-3 text-sm">
            <p className="font-mono tn-nums text-ink">{formatValuationAmount(row.amount)} {row.currency}</p>
            <p className="text-ink-muted">截至 {valuationTimeLabel(row.as_of, timeZone)} · {row.superseded_by ? '已被修订' : '有效记录'}</p>
            <p className="text-xs text-ink-faint">手动记录于 {valuationTimeLabel(row.recorded_at, timeZone)}</p>
            {row.note && <p className="break-words text-ink-muted">{row.note}</p>}
            {row.revision_reason && <p className="break-words text-ink-muted">修订原因：{row.revision_reason}</p>}
            {!row.superseded_by && <Button variant="ghost" size="sm" onClick={() => onRevise(row)}>修订这条快照</Button>}
        </div>)}
    </div>
}

export default function AssetsPage() {
    const { token, user } = useAuth()
    const queryClient = useQueryClient()
    const timeZone = user?.timezone || 'UTC'
    const query = useQuery({ queryKey: ['account-valuations', token], queryFn: () => accountValuationsAPI.overview(token!), enabled: !!token })
    const [editing, setEditing] = useState<{ account: ValuationAccount; original?: AccountValuation } | null>(null)
    const [historyId, setHistoryId] = useState<string | null>(null)
    const [notice, setNotice] = useState('')
    const [exportError, setExportError] = useState('')
    const [exporting, setExporting] = useState(false)
    async function download() {
        if (!token) return
        setExporting(true); setExportError('')
        try {
            const data = await accountValuationsAPI.export(token)
            const url = URL.createObjectURL(new Blob([JSON.stringify(data, null, 2)], { type: 'application/json' }))
            const anchor = document.createElement('a')
            anchor.href = url; anchor.download = `account-valuations-${new Date().toISOString().slice(0, 10)}.json`
            anchor.click(); setTimeout(() => URL.revokeObjectURL(url), 1000)
        } catch (error) { setExportError(error instanceof Error ? error.message : '导出失败，请重试') }
        finally { setExporting(false) }
    }
    function openForm(account: ValuationAccount, original?: AccountValuation) {
        if (!user?.timezone) return
        setNotice(''); setEditing({ account, original })
        window.scrollTo({ top: 0, behavior: 'smooth' })
    }
    const data = query.data
    return <div className="mx-auto max-w-5xl space-y-6 pb-8">
        <header className="flex flex-wrap items-start justify-between gap-4">
            <div><p className="mb-1 text-xs text-ink-faint">个人交易日志</p><h1 className="text-2xl font-semibold tracking-tight text-ink">账户资产</h1><p className="mt-2 max-w-xl text-sm text-ink-muted">把各平台的净资产记在一起，保留每次观察的时间和口径。</p></div>
            <div className="flex flex-wrap gap-2"><Button variant="outline" onClick={() => query.refetch()} disabled={query.isFetching}>刷新</Button><Button variant="secondary" onClick={download} loading={exporting} disabled={!token}>导出快照</Button></div>
        </header>
        {notice && <p role="status" className="text-sm text-ink">{notice}</p>}
        {!user?.timezone && <Callout kind="error">需要先在设置中确认你的时区，才能记录净资产。</Callout>}
        {exportError && <Callout kind="error">{exportError}</Callout>}
        {editing && token && <SnapshotForm key={`${editing.account.public_id}:${editing.original?.public_id ?? 'new'}`} {...editing} token={token} timeZone={timeZone} onCancel={() => setEditing(null)} onDone={() => {
            setEditing(null); setNotice('快照已保存。'); void queryClient.invalidateQueries({ queryKey: ['account-valuations', token] })
        }} />}
        {query.isPending && <LoadingState label="正在读取账户资产…" />}
        {query.error && <Callout kind="error">读取失败：{query.error.message}。可点击刷新重试。</Callout>}
        {data && <>
            <section className="space-y-3" aria-label="已记录资产小计">
                <div className="flex flex-wrap items-center justify-between gap-2"><h2 className="font-semibold text-ink">已记录资产小计</h2><span className="text-sm text-ink-muted">{valuationCoverage(data)}</span></div>
                <p className="text-sm text-ink-muted">按原币分别小计，未进行汇率换算。这些是手动时点估值，不是实时资产或投资收益。</p>
                {data.subtotals.length > 0 && <div className="grid gap-3 sm:grid-cols-3">{data.subtotals.map(subtotal => <div key={subtotal.currency} className="rounded-lg border border-line bg-panel p-4">
                    <p className="text-xs text-ink-muted">{subtotal.currency} · 覆盖 {subtotal.account_count} 个账户</p><p className="mt-2 break-all font-mono text-xl tn-nums text-ink">{formatValuationAmount(subtotal.amount)}</p>
                    <p className="mt-2 text-xs text-ink-muted">截至 {valuationTimeLabel(subtotal.oldest_as_of, timeZone)}{subtotal.oldest_as_of !== subtotal.newest_as_of && ` — ${valuationTimeLabel(subtotal.newest_as_of, timeZone)}（时间不同）`}</p>
                </div>)}</div>}
                {(data.missing_account_count > 0 || data.stale_account_count > 0) && <p className="text-sm text-ink-muted">{data.missing_account_count} 个账户尚未记录；{data.stale_account_count} 个账户超过 {data.stale_after_days} 天未更新。小计只包含已记录的最新快照。</p>}
            </section>
            <section className="space-y-3" aria-label="账户快照">
                {data.accounts.length === 0 && <div className="rounded-lg border border-line bg-panel p-6"><h2 className="font-semibold text-ink">先添加你的交易账户</h2><p className="mt-2 text-sm text-ink-muted">在账户设置中添加 IBKR、Binance、Kraken，再抄录各平台显示的净资产。无需连接平台。</p></div>}
                {data.accounts.map(account => <article key={account.public_id} className="rounded-lg border border-line bg-panel p-5" aria-label={`${account.name} 账户`}>
                    <div className="flex flex-wrap items-start justify-between gap-4"><div className="min-w-0"><h2 className="break-words font-semibold text-ink">{account.name}</h2><p className="text-xs text-ink-faint">{account.broker} · 手动快照</p></div><div className="flex flex-wrap gap-2"><Button variant="secondary" size="sm" disabled={!user?.timezone} onClick={() => openForm(account)}>记录净资产</Button><Button variant="ghost" size="sm" aria-expanded={historyId === account.public_id} onClick={() => setHistoryId(historyId === account.public_id ? null : account.public_id)}>历史与修订</Button></div></div>
                    {account.latest ? <div className="mt-4 space-y-1"><p className="break-all font-mono text-2xl tn-nums text-ink">{formatValuationAmount(account.latest.amount)} <span className="text-sm">{account.latest.currency}</span></p><p className="text-sm text-ink-muted">截至 {valuationTimeLabel(account.latest.as_of, timeZone)}{account.stale ? ' · 超过七天未更新' : ''}</p>{account.latest.note && <p className="break-words text-sm text-ink-muted">{account.latest.note}</p>}</div> : <p className="mt-4 text-sm text-ink-muted">尚未记录净资产</p>}
                    {historyId === account.public_id && token && <SnapshotHistory account={account} token={token} timeZone={timeZone} onRevise={row => openForm(account, row)} />}
                </article>)}
            </section>
        </>}
        <footer className="flex flex-wrap gap-5 border-t border-line pt-4 text-sm text-ink-muted"><Link href="/settings" className="underline underline-offset-4">管理账户</Link><Link href="/dashboard" className="underline underline-offset-4">已记录交易的统计</Link><span>时间按 {timeZone} 显示。导出包含已归档账户与修订历史。</span></footer>
    </div>
}
