'use client'

import { useState } from 'react'
import { useQuery } from '@tanstack/react-query'
import { Check, X } from 'lucide-react'

import { Button } from '@/components/ui/Button'
import { Callout } from '@/components/ui/Callout'
import { StatusPill } from '@/components/ui/StatusPill'
import {
    decisionsAPI,
    type DecisionMarket,
    type TradeCandidateOut,
    type TradeLinkOut,
} from '@/lib/api/decisions'
import {
    formatDecisionApiError,
    formatDecisionDateTime,
    formatDecimalString,
    getLinkInactiveReasonLabel,
    getTradeEventTypeLabel,
    minusMinutesIso,
} from '@/lib/adapters/decisions'
import { cn } from '@/lib/cn'

interface TradeEventPickerProps {
    token: string
    timeZone: string
    impulseSymbol: string
    impulseMarket: DecisionMarket
    occurredAt: string
    existingLinks?: TradeLinkOut[]
    selectedIds: string[]
    onChangeSelectedIds: (ids: string[]) => void
    onSwitchToPendingLink?: () => void
}

const MAX_LINKED_TRADES = 10

export function TradeEventPicker({
    token,
    timeZone,
    impulseSymbol,
    impulseMarket,
    occurredAt,
    existingLinks = [],
    selectedIds,
    onChangeSelectedIds,
    onSwitchToPendingLink,
}: TradeEventPickerProps) {
    const [filterBySymbol, setFilterBySymbol] = useState(true)
    const sinceIso = minusMinutesIso(occurredAt, 5)
    const normalizedImpulseSymbol = impulseSymbol.trim().toUpperCase()

    const query = useQuery({
        queryKey: ['decision-trade-candidates', token, filterBySymbol ? normalizedImpulseSymbol : 'ALL', sinceIso],
        queryFn: () => decisionsAPI.listTradeCandidates(token, {
            symbol: filterBySymbol ? normalizedImpulseSymbol : undefined,
            since: sinceIso,
            limit: 20,
        }),
        enabled: !!token,
    })

    const toggleCandidate = (candidate: TradeCandidateOut) => {
        const id = candidate.position_event_public_id
        if (selectedIds.includes(id)) {
            onChangeSelectedIds(selectedIds.filter((item) => item !== id))
            return
        }
        if (selectedIds.length >= MAX_LINKED_TRADES) return
        onChangeSelectedIds([...selectedIds, id])
    }

    const removeSelectedId = (id: string) => {
        onChangeSelectedIds(selectedIds.filter((item) => item !== id))
    }

    const candidates = query.data ?? []
    const candidateIdSet = new Set(candidates.map((item) => item.position_event_public_id))
    const existingLinkById = new Map(existingLinks.map((link) => [link.position_event_public_id, link]))
    const selectedOutsideCandidates = selectedIds.filter((id) => !candidateIdSet.has(id))
    const hasMismatchSelected = candidates.some(
        (item) => selectedIds.includes(item.position_event_public_id)
            && item.symbol.trim().toUpperCase() !== normalizedImpulseSymbol,
    ) || selectedOutsideCandidates.some(
        (id) => existingLinkById.get(id)?.symbol_matches === false,
    )

    return (
        <div className="space-y-3 rounded-md border border-line bg-canvas p-3">
            <div className="flex flex-wrap items-center justify-between gap-2">
                <p className="text-xs font-semibold text-ink-soft">
                    选择要关联的有效成交（已选 <span className="tn-nums">{selectedIds.length}</span> / {MAX_LINKED_TRADES}）
                </p>
                <div className="flex items-center gap-1" role="group" aria-label="成交标的筛选">
                    <button
                        type="button"
                        onClick={() => setFilterBySymbol(true)}
                        className={cn(
                            'rounded-full border px-2.5 py-0.5 text-[11px] font-medium transition-colors',
                            filterBySymbol
                                ? 'border-ink bg-ink text-canvas'
                                : 'border-line bg-panel text-ink-muted hover:text-ink',
                        )}
                    >
                        仅看 {normalizedImpulseSymbol}
                    </button>
                    <button
                        type="button"
                        onClick={() => setFilterBySymbol(false)}
                        className={cn(
                            'rounded-full border px-2.5 py-0.5 text-[11px] font-medium transition-colors',
                            !filterBySymbol
                                ? 'border-ink bg-ink text-canvas'
                                : 'border-line bg-panel text-ink-muted hover:text-ink',
                        )}
                    >
                        全部标的
                    </button>
                </div>
            </div>

            <p className="tn-nums text-[11px] text-ink-faint">
                仅显示本人有效成交（已排除撤销与作废持仓），时间不早于 {formatDecisionDateTime(sinceIso, timeZone)}。
            </p>

            {selectedOutsideCandidates.length > 0 && (
                <div
                    aria-label="已选但不在当前候选中的关联"
                    className="space-y-1.5 rounded-md border border-line-strong bg-panel-subtle/60 p-2.5"
                >
                    <p className="text-[11px] font-semibold text-ink-soft">
                        已选但不在下方候选列表中的关联（<span className="tn-nums">{selectedOutsideCandidates.length}</span>）
                    </p>
                    <p className="text-[11px] text-ink-faint">
                        包含已失效的历史关联或当前标的筛选外的成交。你可以保留历史关联，或点击「移除」解除关联。
                    </p>
                    <div className="space-y-1.5">
                        {selectedOutsideCandidates.map((id) => {
                            const existing = existingLinkById.get(id)
                            return (
                                <div
                                    key={id}
                                    className="flex flex-wrap items-center justify-between gap-2 rounded-md border border-line bg-panel px-2.5 py-2 text-xs"
                                >
                                    <div className="min-w-0 flex-1 space-y-0.5">
                                        {existing ? (
                                            <>
                                                <div className="flex flex-wrap items-center gap-1.5">
                                                    <span className="font-medium text-ink">
                                                        {getTradeEventTypeLabel(existing.event_type)}
                                                    </span>
                                                    <span className="tn-nums text-[11px] text-ink-muted">
                                                        {formatDecisionDateTime(existing.event_time, timeZone)}
                                                    </span>
                                                    {!existing.active && (
                                                        <StatusPill tone="warning">
                                                            {getLinkInactiveReasonLabel(existing.inactive_reason)}
                                                        </StatusPill>
                                                    )}
                                                    {existing.symbol_matches === false && (
                                                        <StatusPill tone="warning">标的不一致</StatusPill>
                                                    )}
                                                </div>
                                                <p className="font-mono text-[10px] text-ink-faint">{id}</p>
                                            </>
                                        ) : (
                                            <div className="flex flex-wrap items-center gap-1.5">
                                                <span className="text-ink-soft">当前筛选外已选成交</span>
                                                <span className="font-mono text-[11px] text-ink-faint">{id}</span>
                                            </div>
                                        )}
                                    </div>
                                    <button
                                        type="button"
                                        aria-label={`移除已选成交 ${id}`}
                                        onClick={() => removeSelectedId(id)}
                                        className="inline-flex shrink-0 items-center gap-1 rounded-md border border-line px-2 py-1 text-[11px] font-medium text-ink-muted transition-colors hover:border-line-strong hover:bg-panel-subtle hover:text-ink"
                                    >
                                        <X className="h-3 w-3" />
                                        移除
                                    </button>
                                </div>
                            )
                        })}
                    </div>
                </div>
            )}

            {query.isPending && (
                <p className="py-3 text-xs text-ink-muted">正在加载可选成交…</p>
            )}

            {query.error && (
                <Callout kind="error">
                    加载候选成交失败：{formatDecisionApiError(query.error)}
                </Callout>
            )}

            {!query.isPending && !query.error && candidates.length === 0 && (
                <div className="space-y-2.5 rounded-md border border-dashed border-line-strong bg-panel-subtle/60 p-3 text-xs">
                    <p className="font-medium text-ink">
                        {filterBySymbol
                            ? `未找到 ${normalizedImpulseSymbol} 在该时间之后的可关联有效成交。`
                            : '未找到该时间之后的可关联有效成交。'}
                    </p>
                    <p className="text-ink-muted">
                        {impulseMarket === 'HK' || impulseMarket === 'OTHER'
                            ? '港股、期权、USDT 等交易若尚未入账，请改选「已执行 · 待关联」并注明原因。'
                            : '你可以取消标的筛选查看其他成交，或改选「已执行 · 待关联」等入账后再补关联。'}
                    </p>
                    <div className="flex flex-wrap gap-2">
                        {filterBySymbol && (
                            <Button
                                type="button"
                                size="sm"
                                variant="secondary"
                                onClick={() => setFilterBySymbol(false)}
                            >
                                查看全部标的
                            </Button>
                        )}
                        {onSwitchToPendingLink && (
                            <Button
                                type="button"
                                size="sm"
                                variant="secondary"
                                onClick={onSwitchToPendingLink}
                            >
                                改选「已执行 · 待关联」
                            </Button>
                        )}
                    </div>
                </div>
            )}

            {!query.isPending && candidates.length > 0 && (
                <div className="max-h-56 space-y-1.5 overflow-y-auto pr-0.5">
                    {candidates.map((candidate) => {
                        const checked = selectedIds.includes(candidate.position_event_public_id)
                        const symbolMatches = candidate.symbol.trim().toUpperCase() === normalizedImpulseSymbol
                        return (
                            <button
                                key={candidate.position_event_public_id}
                                type="button"
                                aria-pressed={checked}
                                onClick={() => toggleCandidate(candidate)}
                                className={cn(
                                    'flex w-full items-start gap-2.5 rounded-md border p-2.5 text-left transition-colors',
                                    checked
                                        ? 'border-ink bg-panel-subtle'
                                        : 'border-line bg-panel hover:border-line-strong',
                                )}
                            >
                                <span
                                    className={cn(
                                        'mt-0.5 flex h-4 w-4 shrink-0 items-center justify-center rounded border',
                                        checked
                                            ? 'border-ink bg-ink text-canvas'
                                            : 'border-line-strong bg-canvas text-transparent',
                                    )}
                                >
                                    <Check className="h-3 w-3" />
                                </span>
                                <div className="min-w-0 flex-1 space-y-0.5">
                                    <div className="flex flex-wrap items-center justify-between gap-1 text-xs">
                                        <span className="font-mono font-semibold text-ink">
                                            {candidate.symbol}
                                            <span className="ml-1.5 font-sans font-normal text-ink-muted">
                                                {getTradeEventTypeLabel(candidate.event_type)}
                                            </span>
                                        </span>
                                        <span className="tn-nums font-mono text-ink-soft">
                                            {formatDecimalString(candidate.quantity)} @ {formatDecimalString(candidate.price)} {candidate.currency}
                                        </span>
                                    </div>
                                    <div className="flex flex-wrap items-center justify-between gap-1 text-[11px] text-ink-faint">
                                        <span className="truncate">{candidate.account_name}</span>
                                        <span className="tn-nums">
                                            {formatDecisionDateTime(candidate.event_time, timeZone)}
                                        </span>
                                    </div>
                                    {!symbolMatches && (
                                        <p className="text-[11px] text-warning">
                                            标的不一致（冲动为 {normalizedImpulseSymbol}），仍可关联并会标注提示
                                        </p>
                                    )}
                                </div>
                            </button>
                        )
                    })}
                </div>
            )}

            {hasMismatchSelected && (
                <p className="text-[11px] text-warning">
                    提示：已选成交中包含与冲动标的不同的记录，提交后会在关联列表中标明。
                </p>
            )}
        </div>
    )
}
