'use client'

import { useRef, useState, type FormEvent } from 'react'

import DateTimePicker from '@/components/DateTimePicker'
import { Button } from '@/components/ui/Button'
import { Callout } from '@/components/ui/Callout'
import {
    Dialog,
    DialogContent,
    DialogDescription,
    DialogFooter,
    DialogHeader,
    DialogTitle,
} from '@/components/ui/Dialog'
import { Input, Textarea } from '@/components/ui/Input'
import {
    decisionsAPI,
    type DecisionMarket,
    type DecisionPriceCurrency,
    type ImpulseDetail,
    type ImpulseRevisionInput,
    type IntendedAction,
    type TriggerType,
} from '@/lib/api/decisions'
import {
    formatDecisionApiError,
    getDefaultCurrencyForMarket,
    INTENDED_ACTION_OPTIONS,
    MARKET_OPTIONS,
    PRICE_CURRENCY_OPTIONS,
    TRIGGER_TYPE_OPTIONS,
} from '@/lib/adapters/decisions'
import { cn } from '@/lib/cn'

interface ImpulseRevisionDialogProps {
    open: boolean
    onOpenChange: (open: boolean) => void
    impulse: ImpulseDetail
    token: string
    timeZone: string | undefined
    onCompleted: (updated: ImpulseDetail) => void
}

export function ImpulseRevisionDialog(props: ImpulseRevisionDialogProps) {
    if (!props.open) return null
    return <ImpulseRevisionDialogContent {...props} />
}

function ImpulseRevisionDialogContent({
    open,
    onOpenChange,
    impulse,
    token,
    timeZone,
    onCompleted,
}: ImpulseRevisionDialogProps) {
    const cur = impulse.current
    const canEditCooldown = cur.status === 'OPEN'

    const [symbol, setSymbol] = useState(cur.symbol)
    const [market, setMarket] = useState<DecisionMarket>(cur.market)
    const [intendedAction, setIntendedAction] = useState<IntendedAction>(cur.intended_action)
    const [triggerType, setTriggerType] = useState<TriggerType>(cur.trigger_type)
    const [triggerNote, setTriggerNote] = useState(cur.trigger_note)
    const [intentNote, setIntentNote] = useState(cur.intent_note)

    const [seenPrice, setSeenPrice] = useState(cur.seen_price?.price ?? '')
    const [seenPriceCurrency, setSeenPriceCurrency] = useState<DecisionPriceCurrency>(
        cur.seen_price?.currency ?? getDefaultCurrencyForMarket(cur.market),
    )
    const [seenPriceSource, setSeenPriceSource] = useState(cur.seen_price?.source ?? '')
    const [clearSeenPrice, setClearSeenPrice] = useState(false)

    const [editCooldown, setEditCooldown] = useState(false)
    const [cooldownUntil, setCooldownUntil] = useState(cur.cooldown_until)

    // Spec §7.1: 所有原因输入框必填，无默认文案
    const [reason, setReason] = useState('')
    const [error, setError] = useState('')
    const [busy, setBusy] = useState(false)
    const retryRef = useRef<{ payload: string; key: string } | null>(null)

    async function handleSubmit(event: FormEvent) {
        event.preventDefault()
        if (busy) return
        setError('')

        const normalizedSymbol = symbol.trim().toUpperCase()
        if (!normalizedSymbol) {
            setError('标的不能为空。')
            return
        }

        const trimmedReason = reason.trim()
        if (!trimmedReason) {
            setError('修订内容必须填写修改原因。')
            return
        }

        const trimmedPrice = seenPrice.trim()
        const trimmedSource = seenPriceSource.trim()
        if (!clearSeenPrice && trimmedPrice) {
            if (!/^\d{1,12}(\.\d{1,8})?$/.test(trimmedPrice) || Number(trimmedPrice) <= 0) {
                setError('看到的价格须为大于 0 的数字。')
                return
            }
            if (!trimmedSource) {
                setError('填写看到的价格时必须注明来源。')
                return
            }
        }

        const payload: ImpulseRevisionInput = {
            expected_version: cur.version_no,
            reason: trimmedReason,
            symbol: normalizedSymbol,
            market,
            intended_action: intendedAction,
            trigger_type: triggerType,
            trigger_note: triggerNote.trim(),
            intent_note: intentNote.trim(),
            ...(clearSeenPrice
                ? { clear_seen_price: true }
                : trimmedPrice
                    ? {
                        seen_price: {
                            price: trimmedPrice,
                            currency: seenPriceCurrency,
                            source: trimmedSource,
                        },
                    }
                    : {}),
            ...(canEditCooldown && editCooldown ? { cooldown_until: cooldownUntil } : {}),
        }

        const serialized = JSON.stringify(payload)
        if (retryRef.current?.payload !== serialized) {
            retryRef.current = { payload: serialized, key: crypto.randomUUID() }
        }

        setBusy(true)
        try {
            const updated = await decisionsAPI.reviseImpulse(
                impulse.public_id,
                payload,
                retryRef.current.key,
                token,
            )
            retryRef.current = null
            onCompleted(updated)
            onOpenChange(false)
        } catch (err) {
            setError(formatDecisionApiError(err, '保存修订失败，请重试。'))
        } finally {
            setBusy(false)
        }
    }

    return (
        <Dialog open={open} onOpenChange={onOpenChange}>
            <DialogContent size="lg" className="max-h-[88vh] overflow-y-auto p-5 sm:p-6">
                <DialogHeader>
                    <DialogTitle>修订冲动内容</DialogTitle>
                    <DialogDescription>
                        以第 <span className="tn-nums">{cur.version_no + 1}</span> 版追加保存。逆向一问不可修订；已进入终态的系统价格判定不会因修订重算。
                    </DialogDescription>
                </DialogHeader>

                <form onSubmit={handleSubmit} className="space-y-4" noValidate>
                    <div className="grid gap-3 sm:grid-cols-2">
                        <div className="space-y-1">
                            <label htmlFor="revise-symbol" className="block text-xs font-semibold text-ink-soft">
                                标的 <span className="text-loss">*</span>
                            </label>
                            <Input
                                id="revise-symbol"
                                required
                                maxLength={32}
                                value={symbol}
                                onChange={(e) => setSymbol(e.target.value)}
                                className="font-mono uppercase"
                            />
                        </div>
                        <div className="space-y-1">
                            <label htmlFor="revise-market" className="block text-xs font-semibold text-ink-soft">
                                市场
                            </label>
                            <select
                                id="revise-market"
                                value={market}
                                onChange={(e) => setMarket(e.target.value as DecisionMarket)}
                                className="input h-10 text-sm"
                            >
                                {MARKET_OPTIONS.map((option) => (
                                    <option key={option.value} value={option.value}>{option.label}</option>
                                ))}
                            </select>
                        </div>
                    </div>

                    <div className="space-y-1.5">
                        <p className="text-xs font-semibold text-ink-soft">想做什么</p>
                        <div className="grid grid-cols-3 gap-1.5" role="group" aria-label="修订想做什么">
                            {INTENDED_ACTION_OPTIONS.map((option) => (
                                <button
                                    key={option.value}
                                    type="button"
                                    aria-pressed={intendedAction === option.value}
                                    onClick={() => setIntendedAction(option.value)}
                                    className={cn(
                                        'rounded-md border px-2.5 py-1.5 text-xs font-medium transition-colors',
                                        intendedAction === option.value
                                            ? 'border-ink bg-ink text-canvas'
                                            : 'border-line bg-canvas text-ink-soft hover:border-line-strong',
                                    )}
                                >
                                    {option.label}
                                </button>
                            ))}
                        </div>
                    </div>

                    <div className="space-y-1.5">
                        <p className="text-xs font-semibold text-ink-soft">触发类型</p>
                        <div className="grid grid-cols-2 gap-1.5 sm:grid-cols-3" role="group" aria-label="修订触发类型">
                            {TRIGGER_TYPE_OPTIONS.map((option) => (
                                <button
                                    key={option.value}
                                    type="button"
                                    aria-pressed={triggerType === option.value}
                                    onClick={() => setTriggerType(option.value)}
                                    className={cn(
                                        'rounded-md border px-2.5 py-1.5 text-xs font-medium transition-colors',
                                        triggerType === option.value
                                            ? 'border-ink bg-ink text-canvas'
                                            : 'border-line bg-canvas text-ink-soft hover:border-line-strong',
                                    )}
                                >
                                    {option.label}
                                </button>
                            ))}
                        </div>
                    </div>

                    {/* Seen price */}
                    <div className="space-y-2 rounded-md border border-line bg-canvas p-3">
                        <div className="flex flex-wrap items-center justify-between gap-2">
                            <p className="text-xs font-semibold text-ink-soft">看到的价格</p>
                            {cur.seen_price && (
                                <label className="flex cursor-pointer items-center gap-1.5 text-xs text-ink-muted">
                                    <input
                                        type="checkbox"
                                        checked={clearSeenPrice}
                                        onChange={(e) => setClearSeenPrice(e.target.checked)}
                                    />
                                    <span>清除看到的价格</span>
                                </label>
                            )}
                        </div>
                        {!clearSeenPrice && (
                            <div className="space-y-2">
                                <div className="grid grid-cols-[minmax(0,1fr)_5.5rem] gap-2">
                                    <Input
                                        inputMode="decimal"
                                        value={seenPrice}
                                        onChange={(e) => setSeenPrice(e.target.value)}
                                        placeholder="价格（选填）"
                                        className="font-mono tn-nums"
                                        aria-label="修订看到的价格"
                                    />
                                    <select
                                        value={seenPriceCurrency}
                                        onChange={(e) => setSeenPriceCurrency(e.target.value as DecisionPriceCurrency)}
                                        aria-label="修订价格计价单位"
                                        className="input h-10 px-2.5 py-1 text-sm"
                                    >
                                        {PRICE_CURRENCY_OPTIONS.map((ccy) => (
                                            <option key={ccy} value={ccy}>{ccy}</option>
                                        ))}
                                    </select>
                                </div>
                                <Input
                                    maxLength={120}
                                    value={seenPriceSource}
                                    onChange={(e) => setSeenPriceSource(e.target.value)}
                                    placeholder="价格来源（填写价格时必填）"
                                    aria-label="修订价格来源"
                                />
                            </div>
                        )}
                    </div>

                    {/* Cooldown until (OPEN only per §4.1) */}
                    {canEditCooldown && (
                        <div className="space-y-2 rounded-md border border-line bg-canvas p-3">
                            <label className="flex cursor-pointer items-center gap-2 text-xs font-semibold text-ink-soft">
                                <input
                                    type="checkbox"
                                    checked={editCooldown}
                                    onChange={(e) => setEditCooldown(e.target.checked)}
                                />
                                <span>调整冷静期截止时间（只能设在当前时间之后，且不超过 720 小时）</span>
                            </label>
                            {editCooldown && (
                                <DateTimePicker
                                    label="新的冷静期截止时间"
                                    timeZone={timeZone}
                                    value={cooldownUntil}
                                    onChange={setCooldownUntil}
                                />
                            )}
                        </div>
                    )}

                    <div className="space-y-1.5">
                        <label htmlFor="revise-trigger-note" className="block text-xs font-semibold text-ink-soft">
                            触发说明
                        </label>
                        <Textarea
                            id="revise-trigger-note"
                            maxLength={500}
                            value={triggerNote}
                            onChange={(e) => setTriggerNote(e.target.value)}
                            className="min-h-16"
                        />
                    </div>

                    <div className="space-y-1.5">
                        <label htmlFor="revise-intent-note" className="block text-xs font-semibold text-ink-soft">
                            意图说明
                        </label>
                        <Textarea
                            id="revise-intent-note"
                            maxLength={500}
                            value={intentNote}
                            onChange={(e) => setIntentNote(e.target.value)}
                            className="min-h-16"
                        />
                    </div>

                    <div className="space-y-1.5">
                        <label htmlFor="revise-reason" className="block text-xs font-semibold text-ink-soft">
                            修改原因 <span className="text-loss">*</span>
                        </label>
                        <Input
                            id="revise-reason"
                            required
                            maxLength={300}
                            value={reason}
                            onChange={(e) => setReason(e.target.value)}
                            placeholder="请写明本次修订的原因"
                        />
                    </div>

                    {error && (
                        <div role="alert">
                            <Callout kind="error">{error}</Callout>
                        </div>
                    )}

                    <DialogFooter className="flex-wrap">
                        <Button type="button" variant="ghost" disabled={busy} onClick={() => onOpenChange(false)}>
                            取消
                        </Button>
                        <Button type="submit" loading={busy}>保存修订</Button>
                    </DialogFooter>
                </form>
            </DialogContent>
        </Dialog>
    )
}
