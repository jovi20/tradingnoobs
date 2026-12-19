'use client'

import { useRef, useState, type FormEvent } from 'react'

import { Button } from '@/components/ui/Button'
import { Callout } from '@/components/ui/Callout'
import { Input } from '@/components/ui/Input'
import {
    decisionsAPI,
    type DecisionMarket,
    type DecisionPriceCurrency,
    type ManualPriceCreateInput,
    type ManualPriceKind,
    type ManualPriceOut,
    type TouchResult,
} from '@/lib/api/decisions'
import {
    formatDecisionApiError,
    formatTodayInTimeZone,
    getDefaultCurrencyForMarket,
    PRICE_CURRENCY_OPTIONS,
} from '@/lib/adapters/decisions'
import { cn } from '@/lib/cn'

interface ManualPriceFormProps {
    impulseId: string
    market: DecisionMarket
    token: string
    timeZone: string
    original?: ManualPriceOut | null
    onSaved: () => void
    onCancel: () => void
}

export function ManualPriceForm({
    impulseId,
    market,
    token,
    timeZone,
    original,
    onSaved,
    onCancel,
}: ManualPriceFormProps) {
    const isRevision = !!original
    const [kind, setKind] = useState<ManualPriceKind>(original?.kind ?? 'PRICE_OBSERVATION')
    const [observedDate, setObservedDate] = useState(
        () => original?.observed_date ?? formatTodayInTimeZone(timeZone),
    )
    const [price, setPrice] = useState(original?.price ?? '')
    const [currency, setCurrency] = useState<DecisionPriceCurrency>(
        original?.currency ?? getDefaultCurrencyForMarket(market),
    )
    const [touchResult, setTouchResult] = useState<TouchResult>(original?.touch_result ?? 'TOUCHED')
    const [sourceNote, setSourceNote] = useState(original?.source_note ?? '')
    // Spec §7.1: 修订原因必填，无默认文案
    const [reason, setReason] = useState('')
    const [error, setError] = useState('')
    const [busy, setBusy] = useState(false)
    const retryRef = useRef<{ payload: string; key: string } | null>(null)

    async function handleSubmit(event: FormEvent) {
        event.preventDefault()
        if (busy) return
        setError('')

        if (!/^\d{4}-\d{2}-\d{2}$/.test(observedDate)) {
            setError('请选择有效的交易日期。')
            return
        }

        const trimmedPrice = price.trim()
        if (kind === 'PRICE_OBSERVATION') {
            if (!trimmedPrice || !/^\d{1,12}(\.\d{1,8})?$/.test(trimmedPrice) || Number(trimmedPrice) <= 0) {
                setError('某日价格观察必须填写大于 0 的数字价格。')
                return
            }
        } else if (trimmedPrice && (!/^\d{1,12}(\.\d{1,8})?$/.test(trimmedPrice) || Number(trimmedPrice) <= 0)) {
            setError('如填写参考价，须为大于 0 的数字。')
            return
        }

        const trimmedSource = sourceNote.trim()
        if (!trimmedSource) {
            setError('请填写价格或确认的来源说明（例如：券商 App 日线 / Yahoo 页面）。')
            return
        }

        const trimmedReason = reason.trim()
        if (isRevision && !trimmedReason) {
            setError('修订手动价格记录必须填写修订原因。')
            return
        }

        const basePayload: ManualPriceCreateInput = {
            kind,
            observed_date: observedDate,
            price: trimmedPrice ? trimmedPrice : null,
            currency,
            touch_result: kind === 'TOUCH_CONFIRMATION' ? touchResult : null,
            source_note: trimmedSource,
        }

        const payload = isRevision
            ? { ...basePayload, reason: trimmedReason }
            : basePayload

        const serialized = JSON.stringify(payload)
        if (retryRef.current?.payload !== serialized) {
            retryRef.current = { payload: serialized, key: crypto.randomUUID() }
        }

        setBusy(true)
        try {
            if (isRevision && original) {
                await decisionsAPI.reviseManualPrice(
                    original.public_id,
                    { ...basePayload, reason: trimmedReason },
                    retryRef.current.key,
                    token,
                )
            } else {
                await decisionsAPI.createManualPrice(
                    impulseId,
                    basePayload,
                    retryRef.current.key,
                    token,
                )
            }
            retryRef.current = null
            onSaved()
        } catch (err) {
            setError(formatDecisionApiError(err, '保存手动价格失败，请重试。'))
        } finally {
            setBusy(false)
        }
    }

    return (
        <form
            onSubmit={handleSubmit}
            className="space-y-3.5 rounded-md border border-line-strong bg-canvas p-4"
            aria-label={isRevision ? '修订手动填价记录' : '添加手动填价记录'}
            noValidate
        >
            <div className="flex flex-wrap items-center justify-between gap-2">
                <h4 className="text-sm font-semibold text-ink">
                    {isRevision ? '修订手动价格记录' : '手动填价 / 本人确认'}
                </h4>
                <span className="text-[11px] text-ink-faint">核心兜底能力 · 原记录完整保留</span>
            </div>

            <div className="grid grid-cols-2 gap-2" role="group" aria-label="记录类型">
                {([
                    { value: 'PRICE_OBSERVATION', label: '某日价格观察' },
                    { value: 'TOUCH_CONFIRMATION', label: '本人确认触及' },
                ] as const).map((option) => (
                    <button
                        key={option.value}
                        type="button"
                        aria-pressed={kind === option.value}
                        onClick={() => setKind(option.value)}
                        className={cn(
                            'rounded-md border px-3 py-2 text-xs font-medium transition-colors',
                            kind === option.value
                                ? 'border-ink bg-ink text-canvas'
                                : 'border-line bg-panel text-ink-soft hover:border-line-strong',
                        )}
                    >
                        {option.label}
                    </button>
                ))}
            </div>

            <div className="grid gap-3 sm:grid-cols-2">
                <div className="space-y-1">
                    <label htmlFor="manual-price-date" className="block text-xs font-semibold text-ink-soft">
                        观察交易日 <span className="text-loss">*</span>
                    </label>
                    <Input
                        id="manual-price-date"
                        type="date"
                        required
                        value={observedDate}
                        onChange={(e) => setObservedDate(e.target.value)}
                        className="tn-nums"
                    />
                </div>

                <div className="space-y-1">
                    <label htmlFor="manual-price-currency" className="block text-xs font-semibold text-ink-soft">
                        计价单位 <span className="text-loss">*</span>
                    </label>
                    <select
                        id="manual-price-currency"
                        value={currency}
                        onChange={(e) => setCurrency(e.target.value as DecisionPriceCurrency)}
                        className="input h-10 text-sm"
                    >
                        {PRICE_CURRENCY_OPTIONS.map((ccy) => (
                            <option key={ccy} value={ccy}>{ccy}</option>
                        ))}
                    </select>
                </div>
            </div>

            {kind === 'TOUCH_CONFIRMATION' && (
                <div className="space-y-1.5">
                    <p className="text-xs font-semibold text-ink-soft">
                        触及确认结果 <span className="text-loss">*</span>
                    </p>
                    <div className="grid grid-cols-2 gap-2" role="group" aria-label="触及确认结果">
                        {([
                            { value: 'TOUCHED', label: '本人确认：已触及更好价格' },
                            { value: 'NOT_TOUCHED', label: '本人确认：未触及' },
                        ] as const).map((option) => (
                            <button
                                key={option.value}
                                type="button"
                                aria-pressed={touchResult === option.value}
                                onClick={() => setTouchResult(option.value)}
                                className={cn(
                                    'rounded-md border px-3 py-2 text-xs font-medium transition-colors',
                                    touchResult === option.value
                                        ? 'border-ink bg-ink text-canvas'
                                        : 'border-line bg-panel text-ink-soft hover:border-line-strong',
                                )}
                            >
                                {option.label}
                            </button>
                        ))}
                    </div>
                </div>
            )}

            <div className="space-y-1">
                <label htmlFor="manual-price-value" className="block text-xs font-semibold text-ink-soft">
                    {kind === 'PRICE_OBSERVATION' ? '当日价格' : '参考价格（选填）'}{' '}
                    {kind === 'PRICE_OBSERVATION' && <span className="text-loss">*</span>}
                </label>
                <Input
                    id="manual-price-value"
                    inputMode="decimal"
                    required={kind === 'PRICE_OBSERVATION'}
                    value={price}
                    onChange={(e) => setPrice(e.target.value)}
                    placeholder="例如 128.40"
                    className="font-mono tn-nums"
                />
            </div>

            <div className="space-y-1">
                <label htmlFor="manual-price-source" className="block text-xs font-semibold text-ink-soft">
                    来源说明 <span className="text-loss">*</span>
                </label>
                <Input
                    id="manual-price-source"
                    required
                    maxLength={200}
                    value={sourceNote}
                    onChange={(e) => setSourceNote(e.target.value)}
                    placeholder="例如：IBKR 历史日线 / Binance 现货日线"
                />
            </div>

            {isRevision && (
                <div className="space-y-1">
                    <label htmlFor="manual-price-reason" className="block text-xs font-semibold text-ink-soft">
                        修订原因 <span className="text-loss">*</span>
                    </label>
                    <Input
                        id="manual-price-reason"
                        required
                        maxLength={300}
                        value={reason}
                        onChange={(e) => setReason(e.target.value)}
                        placeholder="请写明为什么修订这条价格记录"
                    />
                </div>
            )}

            {error && (
                <div role="alert">
                    <Callout kind="error">{error}</Callout>
                </div>
            )}

            <div className="flex flex-wrap gap-2">
                <Button type="submit" size="sm" loading={busy}>
                    {isRevision ? '保存修订' : '保存手动记录'}
                </Button>
                <Button type="button" size="sm" variant="ghost" disabled={busy} onClick={onCancel}>
                    取消
                </Button>
            </div>
        </form>
    )
}
