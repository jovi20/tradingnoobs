'use client'

import { useRef, useState, type FormEvent } from 'react'
import { ArrowLeft, ChevronDown, ChevronUp, Clock3 } from 'lucide-react'

import DateTimePicker from '@/components/DateTimePicker'
import { Button } from '@/components/ui/Button'
import { Callout } from '@/components/ui/Callout'
import { Input, Textarea } from '@/components/ui/Input'
import { cn } from '@/lib/cn'
import {
    decisionsAPI,
    type ContrarianAnswer,
    type DecisionMarket,
    type DecisionPriceCurrency,
    type ImpulseCreateInput,
    type ImpulseDetail,
    type IntendedAction,
    type TriggerType,
} from '@/lib/api/decisions'
import {
    formatDecisionApiError,
    getContrarianAnswerLabel,
    getDefaultCurrencyForMarket,
    INTENDED_ACTION_OPTIONS,
    MARKET_OPTIONS,
    PRICE_CURRENCY_OPTIONS,
    TRIGGER_TYPE_OPTIONS,
} from '@/lib/adapters/decisions'

interface ImpulseFormProps {
    contrarianAnswer: ContrarianAnswer
    token: string
    timeZone: string | undefined
    onChangeContrarian: () => void
    onSaved: (detail: ImpulseDetail) => void
}

const COOLDOWN_PRESETS = [6, 12, 24, 48, 72] as const

export function ImpulseForm({
    contrarianAnswer,
    token,
    timeZone,
    onChangeContrarian,
    onSaved,
}: ImpulseFormProps) {
    const [symbol, setSymbol] = useState('')
    const [market, setMarket] = useState<DecisionMarket>('US')
    // Spec §7.1: 两组必选 chip 不预选，无默认值
    const [intendedAction, setIntendedAction] = useState<IntendedAction | null>(null)
    const [triggerType, setTriggerType] = useState<TriggerType | null>(null)

    const [showOptional, setShowOptional] = useState(false)
    const [cooldownHours, setCooldownHours] = useState('24')
    const [seenPrice, setSeenPrice] = useState('')
    const [seenPriceCurrency, setSeenPriceCurrency] = useState<DecisionPriceCurrency>('USD')
    const [seenPriceSource, setSeenPriceSource] = useState('')
    const [triggerNote, setTriggerNote] = useState('')
    const [intentNote, setIntentNote] = useState('')

    const [isBackfill, setIsBackfill] = useState(false)
    const [backfillOccurredAt, setBackfillOccurredAt] = useState(() => new Date().toISOString())
    const [backfillReason, setBackfillReason] = useState('')

    const [error, setError] = useState('')
    const [busy, setBusy] = useState(false)
    const retryRef = useRef<{ payload: string; key: string } | null>(null)

    const handleMarketSelect = (nextMarket: DecisionMarket) => {
        setMarket(nextMarket)
        if (!seenPrice.trim()) {
            setSeenPriceCurrency(getDefaultCurrencyForMarket(nextMarket))
        }
    }

    const parsedCooldown = Number(cooldownHours)
    const effectiveCooldownLabel = Number.isInteger(parsedCooldown) && parsedCooldown >= 1 && parsedCooldown <= 720
        ? parsedCooldown
        : 24

    async function handleSubmit(event: FormEvent) {
        event.preventDefault()
        if (busy) return
        setError('')

        if (!timeZone) {
            setError('请先在设置中确认你的个人时区，再记录冲动。')
            return
        }

        const normalizedSymbol = symbol.trim().toUpperCase()
        if (!normalizedSymbol) {
            setError('请填写标的（例如 NVDA、BTC、0700.HK）。')
            return
        }

        if (!intendedAction) {
            setError('请选择「想做什么」，系统不自动代选。')
            return
        }

        if (!triggerType) {
            setError('请选择「触发类型」。')
            return
        }

        if (!Number.isInteger(parsedCooldown) || parsedCooldown < 1 || parsedCooldown > 720) {
            setError('冷静时长需为 1 到 720 之间的整数小时。')
            return
        }

        const trimmedPrice = seenPrice.trim()
        const trimmedSource = seenPriceSource.trim()
        if (trimmedPrice) {
            if (!/^\d{1,12}(\.\d{1,8})?$/.test(trimmedPrice) || Number(trimmedPrice) <= 0) {
                setError('看到的价格须为大于 0 的数字（最多 12 位整数、8 位小数）。')
                return
            }
            if (!trimmedSource) {
                setError('填写看到的价格时，必须注明价格来源（例如 IBKR 盘口）。')
                return
            }
        }

        const trimmedBackfillReason = backfillReason.trim()
        if (isBackfill && !backfillOccurredAt.trim()) {
            setError('补记模式必须选择冲动发生时间。')
            return
        }
        if (isBackfill && !trimmedBackfillReason) {
            setError('补记模式必须写明补记原因。')
            return
        }

        const payload: ImpulseCreateInput = {
            contrarian_answer: contrarianAnswer,
            symbol: normalizedSymbol,
            market,
            intended_action: intendedAction,
            trigger_type: triggerType,
            trigger_note: triggerNote.trim(),
            intent_note: intentNote.trim(),
            seen_price: trimmedPrice
                ? {
                    price: trimmedPrice,
                    currency: seenPriceCurrency,
                    source: trimmedSource,
                }
                : null,
            cooldown_hours: parsedCooldown,
            backfill: isBackfill
                ? {
                    occurred_at: backfillOccurredAt,
                    reason: trimmedBackfillReason,
                }
                : null,
        }

        const serialized = JSON.stringify(payload)
        if (retryRef.current?.payload !== serialized) {
            retryRef.current = { payload: serialized, key: crypto.randomUUID() }
        }

        setBusy(true)
        try {
            const detail = await decisionsAPI.createImpulse(payload, retryRef.current.key, token)
            retryRef.current = null
            onSaved(detail)
        } catch (err) {
            setError(formatDecisionApiError(err, '保存失败，请检查后重试。'))
        } finally {
            setBusy(false)
        }
    }

    return (
        <form onSubmit={handleSubmit} className="mx-auto w-full max-w-md space-y-4 pb-24 md:pb-4" noValidate>
            <div className="flex flex-wrap items-center justify-between gap-2">
                <button
                    type="button"
                    onClick={onChangeContrarian}
                    className="inline-flex items-center gap-1 text-xs font-medium text-ink-muted transition-colors hover:text-ink"
                >
                    <ArrowLeft className="h-3.5 w-3.5" />
                    重答逆向一问
                </button>
                <span className="rounded-full bg-panel-subtle px-2.5 py-1 text-xs font-medium text-ink-soft">
                    如果今天没涨：{getContrarianAnswerLabel(contrarianAnswer)}
                </span>
            </div>

            {!timeZone && (
                <Callout kind="warning" title="需要先确认个人时区">
                    请先到设置页面选择并保存你的时区，才能提交决策记录。
                </Callout>
            )}

            {/* Core above-the-fold block: fits cleanly in 390x844 single screen */}
            <div className="space-y-3.5 rounded-lg border border-line bg-panel p-4 shadow-panel dark:shadow-none">
                <div className="space-y-2">
                    <label htmlFor="impulse-symbol" className="block text-xs font-semibold text-ink-soft">
                        标的 <span className="text-loss">*</span>
                    </label>
                    <Input
                        id="impulse-symbol"
                        required
                        autoFocus
                        maxLength={32}
                        value={symbol}
                        onChange={(e) => setSymbol(e.target.value)}
                        placeholder="如 NVDA、BTC、0700.HK"
                        className="h-10 font-mono uppercase"
                        autoCapitalize="characters"
                        autoCorrect="off"
                    />
                    <div
                        className="grid grid-cols-4 gap-1.5"
                        role="group"
                        aria-label="选择市场"
                    >
                        {MARKET_OPTIONS.map((option) => {
                            const selected = market === option.value
                            return (
                                <button
                                    key={option.value}
                                    type="button"
                                    aria-pressed={selected}
                                    onClick={() => handleMarketSelect(option.value)}
                                    className={cn(
                                        'min-h-[36px] rounded-md border px-2 py-1.5 text-xs font-medium transition-colors',
                                        selected
                                            ? 'border-ink bg-ink text-canvas'
                                            : 'border-line bg-canvas text-ink-muted hover:border-line-strong hover:text-ink',
                                    )}
                                >
                                    {option.label}
                                </button>
                            )
                        })}
                    </div>
                </div>

                <div className="space-y-1.5">
                    <p id="impulse-action-label" className="text-xs font-semibold text-ink-soft">
                        想做什么 <span className="text-loss">*</span>
                        <span className="ml-1.5 font-normal text-ink-faint">必选，无默认</span>
                    </p>
                    <div
                        role="group"
                        aria-labelledby="impulse-action-label"
                        className="grid grid-cols-2 gap-2"
                    >
                        {INTENDED_ACTION_OPTIONS.map((option) => {
                            const selected = intendedAction === option.value
                            return (
                                <button
                                    key={option.value}
                                    type="button"
                                    aria-pressed={selected}
                                    onClick={() => setIntendedAction(option.value)}
                                    className={cn(
                                        'min-h-[40px] rounded-md border px-3 py-2 text-sm font-medium transition-colors',
                                        selected
                                            ? 'border-ink bg-ink text-canvas'
                                            : 'border-line bg-canvas text-ink-soft hover:border-line-strong hover:bg-panel-subtle',
                                    )}
                                >
                                    {option.label}
                                </button>
                            )
                        })}
                    </div>
                </div>

                <div className="space-y-1.5">
                    <p id="impulse-trigger-label" className="text-xs font-semibold text-ink-soft">
                        触发类型 <span className="text-loss">*</span>
                        <span className="ml-1.5 font-normal text-ink-faint">必选</span>
                    </p>
                    <div
                        role="group"
                        aria-labelledby="impulse-trigger-label"
                        className="grid grid-cols-2 gap-2"
                    >
                        {TRIGGER_TYPE_OPTIONS.map((option) => {
                            const selected = triggerType === option.value
                            return (
                                <button
                                    key={option.value}
                                    type="button"
                                    aria-pressed={selected}
                                    onClick={() => setTriggerType(option.value)}
                                    className={cn(
                                        'min-h-[40px] rounded-md border px-3 py-2 text-sm font-medium transition-colors',
                                        selected
                                            ? 'border-ink bg-ink text-canvas'
                                            : 'border-line bg-canvas text-ink-soft hover:border-line-strong hover:bg-panel-subtle',
                                    )}
                                >
                                    {option.label}
                                </button>
                            )
                        })}
                    </div>
                </div>
            </div>

            {/* Collapsible optional details: seen price, cooldown duration, notes, backfill */}
            <div className="rounded-lg border border-line bg-panel">
                <button
                    type="button"
                    aria-expanded={showOptional}
                    onClick={() => setShowOptional((prev) => !prev)}
                    className="flex w-full items-center justify-between gap-2 px-4 py-3 text-left text-xs font-medium text-ink-muted transition-colors hover:text-ink"
                >
                    <span className="inline-flex items-center gap-1.5">
                        <Clock3 className="h-3.5 w-3.5" />
                        更多选项：看到的价格、冷静时长（默认 <span className="tn-nums">{effectiveCooldownLabel}h</span>）、备注或补记
                    </span>
                    {showOptional ? <ChevronUp className="h-4 w-4 shrink-0" /> : <ChevronDown className="h-4 w-4 shrink-0" />}
                </button>

                {showOptional && (
                    <div className="space-y-4 border-t border-line px-4 py-4">
                        {/* Cooldown duration */}
                        <div className="space-y-2">
                            <label htmlFor="impulse-cooldown-hours" className="block text-xs font-semibold text-ink-soft">
                                冷静时长（小时，1–720）
                            </label>
                            <div className="flex flex-wrap gap-1.5">
                                {COOLDOWN_PRESETS.map((hours) => (
                                    <button
                                        key={hours}
                                        type="button"
                                        onClick={() => setCooldownHours(String(hours))}
                                        className={cn(
                                            'tn-nums rounded-md border px-2.5 py-1 text-xs font-medium transition-colors',
                                            cooldownHours === String(hours)
                                                ? 'border-ink bg-ink text-canvas'
                                                : 'border-line bg-canvas text-ink-muted hover:border-line-strong',
                                        )}
                                    >
                                        {hours}h
                                    </button>
                                ))}
                            </div>
                            <Input
                                id="impulse-cooldown-hours"
                                type="number"
                                min={1}
                                max={720}
                                step={1}
                                value={cooldownHours}
                                onChange={(e) => setCooldownHours(e.target.value)}
                                className="tn-nums"
                            />
                        </div>

                        {/* Seen price */}
                        <div className="space-y-2">
                            <p className="text-xs font-semibold text-ink-soft">当下看到的价格（选填）</p>
                            <div className="grid grid-cols-[minmax(0,1fr)_5.5rem] gap-2">
                                <Input
                                    inputMode="decimal"
                                    value={seenPrice}
                                    onChange={(e) => setSeenPrice(e.target.value)}
                                    placeholder="例如 132.50"
                                    className="font-mono tn-nums"
                                    aria-label="看到的价格"
                                />
                                <select
                                    value={seenPriceCurrency}
                                    onChange={(e) => setSeenPriceCurrency(e.target.value as DecisionPriceCurrency)}
                                    aria-label="价格计价单位"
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
                                placeholder="价格来源（填价格时必填，如 IBKR 盘口 / TradingView）"
                                aria-label="价格来源"
                            />
                        </div>

                        {/* Notes */}
                        <div className="space-y-2">
                            <label htmlFor="impulse-trigger-note" className="block text-xs font-semibold text-ink-soft">
                                触发说明（选填）
                            </label>
                            <Textarea
                                id="impulse-trigger-note"
                                maxLength={500}
                                value={triggerNote}
                                onChange={(e) => setTriggerNote(e.target.value)}
                                placeholder="看到了什么消息、行情或情绪波动？"
                                className="min-h-20"
                            />
                        </div>

                        <div className="space-y-2">
                            <label htmlFor="impulse-intent-note" className="block text-xs font-semibold text-ink-soft">
                                原本打算怎么做（选填）
                            </label>
                            <Textarea
                                id="impulse-intent-note"
                                maxLength={500}
                                value={intentNote}
                                onChange={(e) => setIntentNote(e.target.value)}
                                placeholder="原本想买多少、打算在哪里止损或退出？"
                                className="min-h-20"
                            />
                        </div>

                        {/* Backfill toggle */}
                        <div className="space-y-3 rounded-md border border-line bg-canvas p-3">
                            <label className="flex cursor-pointer items-center gap-2 text-xs font-semibold text-ink-soft">
                                <input
                                    type="checkbox"
                                    checked={isBackfill}
                                    onChange={(e) => setIsBackfill(e.target.checked)}
                                    className="h-4 w-4 rounded border-line"
                                />
                                <span>这是一条补记（非当下发生的冲动）</span>
                            </label>
                            {isBackfill && (
                                <div className="space-y-3 pt-1">
                                    <DateTimePicker
                                        label="冲动发生时间"
                                        required
                                        timeZone={timeZone}
                                        value={backfillOccurredAt}
                                        onChange={setBackfillOccurredAt}
                                    />
                                    <div className="space-y-1">
                                        <label htmlFor="impulse-backfill-reason" className="block text-xs font-semibold text-ink-soft">
                                            补记原因 <span className="text-loss">*</span>
                                        </label>
                                        <Input
                                            id="impulse-backfill-reason"
                                            required
                                            maxLength={300}
                                            value={backfillReason}
                                            onChange={(e) => setBackfillReason(e.target.value)}
                                            placeholder="请写明为什么事后补记"
                                        />
                                        <p className="text-[11px] text-ink-faint">
                                            补记时间必须早于当前时间且在 30 天以内，保存后会在列表与镜像中标出「补记」。
                                        </p>
                                    </div>
                                </div>
                            )}
                        </div>
                    </div>
                )}
            </div>

            {error && (
                <div role="alert">
                    <Callout kind="error">{error}</Callout>
                </div>
            )}

            {/* Sticky primary CTA positioned strictly above MobileBottomNav on mobile (390px) */}
            <div
                data-testid="impulse-sticky-bar"
                className="sticky bottom-[calc(5rem+env(safe-area-inset-bottom))] z-30 -mx-4 border-t border-line bg-canvas/95 px-4 py-3 backdrop-blur-sm md:static md:mx-0 md:border-0 md:bg-transparent md:p-0"
            >
                <Button
                    type="submit"
                    size="lg"
                    loading={busy}
                    disabled={!timeZone}
                    className="min-h-[46px] w-full text-sm font-semibold"
                >
                    先等待（冷静 <span className="tn-nums">{effectiveCooldownLabel}</span> 小时）
                </Button>
            </div>
        </form>
    )
}
