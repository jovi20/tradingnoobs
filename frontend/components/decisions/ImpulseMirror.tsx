'use client'

import Link from 'next/link'
import { useState } from 'react'
import { useQuery } from '@tanstack/react-query'
import { ChevronDown, ChevronUp } from 'lucide-react'

import { Callout } from '@/components/ui/Callout'
import { StatusPill } from '@/components/ui/StatusPill'
import {
    decisionsAPI,
    type DecisionMarket,
    type EntryMode,
    type MirrorOut,
} from '@/lib/api/decisions'
import {
    formatDecisionApiError,
    formatDecisionDateTime,
    formatDecimalString,
    formatMirrorCollapsedSummary,
    formatMirrorReviewSummary,
    formatPriceOutcomeSummary,
    getDisplayStateMeta,
    getIntendedActionLabel,
    getMarketLabel,
    getTradeEventTypeLabel,
    getTriggerTypeLabel,
    isMirrorEmpty,
} from '@/lib/adapters/decisions'
import { cn } from '@/lib/cn'

interface ImpulseMirrorProps {
    symbol: string
    market: DecisionMarket
    token: string
    timeZone: string
    defaultExpanded?: boolean
    initialMirror?: MirrorOut | null
}

export function ImpulseMirror({
    symbol,
    market,
    token,
    timeZone,
    defaultExpanded = false,
    initialMirror,
}: ImpulseMirrorProps) {
    const normalizedSymbol = symbol.trim().toUpperCase()
    const [expanded, setExpanded] = useState(defaultExpanded)
    const [entryModeFilter, setEntryModeFilter] = useState<'ALL' | EntryMode>('ALL')

    const query = useQuery({
        queryKey: ['decision-mirror', token, normalizedSymbol, market],
        queryFn: () => decisionsAPI.getMirror(token, { symbol: normalizedSymbol, market }),
        enabled: !!token && !!normalizedSymbol && !initialMirror,
        initialData: initialMirror ?? undefined,
    })

    if (!normalizedSymbol) return null

    if (query.isPending) {
        return (
            <div className="rounded-lg border border-line bg-panel px-4 py-3 text-xs text-ink-muted">
                正在读取 <span className="font-mono text-ink">{normalizedSymbol}</span> 的过往记录镜像…
            </div>
        )
    }

    if (query.error) {
        return (
            <Callout kind="error">
                镜像读取失败：{formatDecisionApiError(query.error)}
            </Callout>
        )
    }

    const mirror = query.data
    if (!mirror) return null

    const empty = isMirrorEmpty(mirror)
    const collapsedSummary = formatMirrorCollapsedSummary(mirror)
    const reviewSummary = formatMirrorReviewSummary(mirror.review_counts, mirror.min_sample_for_ratio)
    const filteredImpulses = entryModeFilter === 'ALL'
        ? mirror.past_impulses
        : mirror.past_impulses.filter((item) => item.entry_mode === entryModeFilter)
    const hasBackfill = mirror.past_impulses.some((item) => item.entry_mode === 'BACKFILL')

    return (
        <section
            aria-label={`${mirror.symbol} 冲动镜像`}
            className="rounded-lg border border-line bg-panel shadow-panel dark:shadow-none"
        >
            <button
                type="button"
                aria-expanded={expanded}
                onClick={() => setExpanded((prev) => !prev)}
                className="flex w-full items-center justify-between gap-3 px-4 py-3.5 text-left transition-colors hover:bg-panel-subtle/50"
            >
                <div className="min-w-0 flex-1">
                    <div className="flex flex-wrap items-center gap-2">
                        <span className="text-[11px] font-semibold uppercase tracking-wider text-ink-faint">
                            只读镜像
                        </span>
                        <span className="font-mono text-xs font-semibold text-ink">
                            {mirror.symbol}
                        </span>
                        <span className="text-xs text-ink-faint">{getMarketLabel(mirror.market)}</span>
                    </div>
                    <p className="tn-nums mt-1 text-sm font-medium text-ink">
                        {collapsedSummary}
                    </p>
                </div>
                <span className="inline-flex shrink-0 items-center gap-1 text-xs text-ink-muted">
                    {expanded ? '收起' : '展开'}
                    {expanded ? <ChevronUp className="h-4 w-4" /> : <ChevronDown className="h-4 w-4" />}
                </span>
            </button>

            {expanded && (
                <div className="space-y-5 border-t border-line px-4 py-4">
                    {/* Active improvement */}
                    {mirror.active_improvement && (
                        <div className="rounded-md border border-line-strong bg-panel-subtle p-3">
                            <p className="text-[11px] font-semibold uppercase tracking-wider text-ink-faint">
                                当前活跃改进项
                            </p>
                            <p className="mt-1 break-words text-sm leading-6 text-ink">
                                {mirror.active_improvement.current.text}
                            </p>
                        </div>
                    )}

                    {/* Empty state: factual only, zero placeholder conclusions */}
                    {empty && (
                        <p className="text-xs leading-5 text-ink-muted">
                            暂无该标的的过往冲动、成交记录或活跃改进项。
                        </p>
                    )}

                    {/* Past impulse review counts */}
                    {(mirror.past_impulses.length > 0 || reviewSummary.reviewedTotal > 0 || reviewSummary.unreviewedCount > 0) && (
                        <div className="space-y-2.5">
                            <div className="flex flex-wrap items-center justify-between gap-2">
                                <h3 className="text-xs font-semibold text-ink-soft">同标的过往复核</h3>
                                <span className="tn-nums text-[11px] text-ink-faint">
                                    {reviewSummary.sampleNote}
                                </span>
                            </div>

                            <div className="grid grid-cols-2 gap-2 sm:grid-cols-4">
                                {reviewSummary.items.map((item) => (
                                    <div
                                        key={item.key}
                                        className="rounded-md border border-line bg-canvas p-2.5"
                                    >
                                        <p className="text-[11px] text-ink-muted">{item.label}</p>
                                        <p className="tn-nums mt-1 text-base font-semibold text-ink">
                                            {item.count}
                                            {item.ratioLabel && (
                                                <span className="ml-1.5 text-xs font-normal text-ink-muted">
                                                    ({item.ratioLabel})
                                                </span>
                                            )}
                                        </p>
                                    </div>
                                ))}
                            </div>

                            <div className="tn-nums flex flex-wrap gap-x-4 gap-y-1 text-xs text-ink-muted">
                                <span>未复核（单列）：{reviewSummary.unreviewedCount}</span>
                                <span>迟到复核：{reviewSummary.lateReviewedCount}</span>
                                <span>冷静期内执行：{reviewSummary.executedDuringCooldownCount}</span>
                            </div>
                        </div>
                    )}

                    {/* Price outcome summaries (7d / 30d) — neutral direction colors only */}
                    {mirror.price_outcomes && mirror.price_outcomes.length > 0 && (
                        <div className="space-y-2">
                            <h3 className="text-xs font-semibold text-ink-soft">
                                放弃后的价格方向统计（仅描述方向）
                            </h3>
                            <div className="space-y-2">
                                {mirror.price_outcomes.map((outcome) => {
                                    const view = formatPriceOutcomeSummary(outcome, mirror.min_sample_for_ratio)
                                    return (
                                        <div
                                            key={outcome.days}
                                            className="rounded-md border border-line bg-canvas p-3 text-xs"
                                        >
                                            <div className="flex flex-wrap items-center justify-between gap-2">
                                                <span className="font-semibold text-ink">{view.title}</span>
                                                <span className="tn-nums text-ink-faint">{view.sampleNote}</span>
                                            </div>
                                            <p className="tn-nums mt-1.5 font-mono text-ink-soft">
                                                {view.countsText}
                                            </p>
                                            {view.ratiosText && (
                                                <p className="tn-nums mt-1 text-ink-muted">
                                                    {view.ratiosText}
                                                </p>
                                            )}
                                            {view.manualCountNote && (
                                                <p className="tn-nums mt-1 text-[11px] text-ink-faint">
                                                    {view.manualCountNote}
                                                </p>
                                            )}
                                        </div>
                                    )
                                })}
                            </div>
                        </div>
                    )}

                    {/* Past impulses list with optional LIVE / BACKFILL filter */}
                    {mirror.past_impulses.length > 0 && (
                        <div className="space-y-2.5">
                            <div className="flex flex-wrap items-center justify-between gap-2">
                                <h3 className="text-xs font-semibold text-ink-soft">
                                    过往冲动（最近 <span className="tn-nums">{mirror.past_impulses.length}</span> 条）
                                </h3>
                                {hasBackfill && (
                                    <div className="flex items-center gap-1" role="group" aria-label="按记录方式筛选">
                                        {([
                                            { value: 'ALL', label: '全部' },
                                            { value: 'LIVE', label: '当下' },
                                            { value: 'BACKFILL', label: '补记' },
                                        ] as const).map((tab) => (
                                            <button
                                                key={tab.value}
                                                type="button"
                                                onClick={() => setEntryModeFilter(tab.value)}
                                                className={cn(
                                                    'rounded-full border px-2 py-0.5 text-[11px] font-medium transition-colors',
                                                    entryModeFilter === tab.value
                                                        ? 'border-ink bg-ink text-canvas'
                                                        : 'border-line bg-canvas text-ink-muted hover:text-ink',
                                                )}
                                            >
                                                {tab.label}
                                            </button>
                                        ))}
                                    </div>
                                )}
                            </div>
                            <div className="space-y-2">
                                {filteredImpulses.map((item) => {
                                    const stateMeta = getDisplayStateMeta(item.display_state)
                                    return (
                                        <Link
                                            key={item.public_id}
                                            href={`/decisions/${item.public_id}`}
                                            className="block rounded-md border border-line bg-canvas p-3 transition-colors hover:border-line-strong"
                                        >
                                            <div className="flex flex-wrap items-center justify-between gap-2">
                                                <div className="flex flex-wrap items-center gap-1.5 text-xs">
                                                    <span className="font-medium text-ink">
                                                        {getIntendedActionLabel(item.intended_action)}
                                                    </span>
                                                    <span className="text-ink-faint">·</span>
                                                    <span className="text-ink-muted">
                                                        {getTriggerTypeLabel(item.trigger_type)}
                                                    </span>
                                                    {item.entry_mode === 'BACKFILL' && (
                                                        <StatusPill tone="warning">补记</StatusPill>
                                                    )}
                                                </div>
                                                <StatusPill tone={stateMeta.tone}>{stateMeta.label}</StatusPill>
                                            </div>
                                            <p className="tn-nums mt-1 text-[11px] text-ink-faint">
                                                发生于 {formatDecisionDateTime(item.occurred_at, timeZone)}
                                                {item.seen_price && (
                                                    <span>
                                                        {' '}· 看到价 <span className="font-mono">{formatDecimalString(item.seen_price.price)} {item.seen_price.currency}</span>
                                                    </span>
                                                )}
                                            </p>
                                        </Link>
                                    )
                                })}
                            </div>
                        </div>
                    )}

                    {/* Related effective trades */}
                    <div className="space-y-2">
                        <h3 className="text-xs font-semibold text-ink-soft">同标的近期有效成交</h3>
                        {mirror.related_trades.length === 0 ? (
                            <p className="text-xs text-ink-muted">
                                {mirror.related_trades_note
                                    ?? (mirror.market === 'HK' || mirror.market === 'OTHER'
                                        ? '该市场成交尚未入账，暂不显示关联成交。'
                                        : '暂无同标的已记录有效成交。')}
                            </p>
                        ) : (
                            <div className="space-y-1.5">
                                {mirror.related_trades.map((trade) => (
                                    <Link
                                        key={trade.position_event_public_id}
                                        href={`/positions/${trade.trading_position_public_id}`}
                                        className="flex flex-wrap items-center justify-between gap-2 rounded-md border border-line bg-canvas px-3 py-2 text-xs transition-colors hover:border-line-strong"
                                    >
                                        <span className="font-medium text-ink">
                                            {getTradeEventTypeLabel(trade.event_type)}
                                            {trade.account_name ? ` · ${trade.account_name}` : ''}
                                        </span>
                                        <span className="tn-nums font-mono text-ink-muted">
                                            {trade.quantity ? `${formatDecimalString(trade.quantity)} @ ` : ''}
                                            {trade.price ? `${formatDecimalString(trade.price)} ${trade.currency ?? ''}` : ''}
                                        </span>
                                        <span className="tn-nums text-[11px] text-ink-faint">
                                            {formatDecisionDateTime(trade.event_time, timeZone)}
                                        </span>
                                    </Link>
                                ))}
                            </div>
                        )}
                    </div>
                </div>
            )}
        </section>
    )
}
