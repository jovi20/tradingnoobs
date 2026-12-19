'use client'

import Link from 'next/link'
import { useRef, useState } from 'react'

import { Button } from '@/components/ui/Button'
import { Callout } from '@/components/ui/Callout'
import { MetricTile } from '@/components/ui/MetricTile'
import { StatusPill } from '@/components/ui/StatusPill'
import { decisionsAPI, type ImpulseDisplayState, type WeeklyCurrentOut } from '@/lib/api/decisions'
import {
    formatDecisionApiError,
    formatDecisionDateTime,
    formatDecimalString,
    getDisplayStateMeta,
    getIntendedActionLabel,
    getMarketLabel,
    getTradeEventTypeLabel,
    isWeekClosedError,
    splitWeeklyImpulsesDue,
} from '@/lib/adapters/decisions'

interface WeeklySummaryProps {
    data: WeeklyCurrentOut
    token: string
    timeZone: string
    onArchived: (count: number) => void
    onWeekClosed: () => void
}

const UNBOOKED_FALLBACK_NOTE = '港股、期权、USDT 成交尚未入账'

export function WeeklySummary({
    data,
    token,
    timeZone,
    onArchived,
    onWeekClosed,
}: WeeklySummaryProps) {
    const [archiving, setArchiving] = useState(false)
    const [archiveError, setArchiveError] = useState('')
    const archiveRetryRef = useRef<{ weekStart: string; key: string } | null>(null)

    const { overdue, currentWeek: dueThisWeek } = splitWeeklyImpulsesDue(data)
    const thisWeekImpulseTotal = data.impulses_this_week.total
    const thisWeekImpulseByState = data.impulses_this_week.by_state
    const finhubNextImprovements = data.finhub_next_improvements

    async function handleArchiveOverdue() {
        if (archiving || overdue.length === 0) return
        setArchiveError('')
        const weekStart = data.week.week_start
        if (archiveRetryRef.current?.weekStart !== weekStart) {
            archiveRetryRef.current = { weekStart, key: crypto.randomUUID() }
        }
        setArchiving(true)
        try {
            const result = await decisionsAPI.archiveOverdueImpulses(
                { week_start: weekStart },
                archiveRetryRef.current.key,
                token,
            )
            archiveRetryRef.current = null
            onArchived(result.archived_count)
        } catch (err) {
            if (isWeekClosedError(err)) {
                archiveRetryRef.current = null
                onWeekClosed()
                return
            }
            setArchiveError(formatDecisionApiError(err, '归档过期冲动失败，请重试。'))
        } finally {
            setArchiving(false)
        }
    }

    return (
        <div className="space-y-6">
            {/* Top metrics */}
            <section aria-label="本周关键计数" className="grid grid-cols-2 gap-3 lg:grid-cols-4">
                <MetricTile
                    label="本周有效成交"
                    value={String(data.trades.length)}
                    detail={`其中待补理由 ${data.pending_reasons.length} 笔`}
                />
                <MetricTile
                    label="本周新建冲动"
                    value={String(thisWeekImpulseTotal)}
                    detail={`本周到期未复核 ${dueThisWeek.length} 条`}
                />
                <MetricTile
                    label="过期未复核"
                    value={String(overdue.length)}
                    detail="本周开始前已到期"
                    tone={overdue.length > 0 ? 'warning' : 'neutral'}
                />
                <MetricTile
                    label="当前持仓 / 待关联"
                    value={`${data.open_positions.length} / ${data.unbooked.pending_link_count}`}
                    detail="已记录开仓 / 待关联冲动"
                />
            </section>

            {/* Overdue unreviewed impulses + one-click archive */}
            {overdue.length > 0 && (
                <section
                    aria-label="过期未复核冲动"
                    className="space-y-3 rounded-lg border border-warning/35 bg-panel p-5 shadow-panel dark:shadow-none"
                >
                    <div className="flex flex-wrap items-start justify-between gap-3">
                        <div className="min-w-0">
                            <h2 className="text-base font-semibold text-ink">
                                过期未复核冲动（<span className="tn-nums">{overdue.length}</span> 条）
                            </h2>
                            <p className="mt-1 text-xs leading-5 text-ink-muted">
                                这些冲动的冷静期在本周开始之前就已经结束。一键归档会将其标为「已归档（未复核）」，历史完整保留，日后仍可迟到复核。
                            </p>
                        </div>
                        <Button
                            type="button"
                            variant="secondary"
                            size="sm"
                            loading={archiving}
                            onClick={handleArchiveOverdue}
                        >
                            一键归档过期未复核
                        </Button>
                    </div>

                    {archiveError && (
                        <div role="alert">
                            <Callout kind="error">{archiveError}</Callout>
                        </div>
                    )}

                    <div className="space-y-2">
                        {overdue.map((item) => (
                            <Link
                                key={item.public_id}
                                href={`/decisions/${item.public_id}`}
                                className="flex flex-wrap items-center justify-between gap-2 rounded-md border border-line bg-canvas px-3 py-2 text-xs transition-colors hover:border-line-strong"
                            >
                                <span className="font-medium text-ink">
                                    <span className="font-mono">{item.symbol}</span> · {getMarketLabel(item.market)} · {getIntendedActionLabel(item.intended_action)}
                                </span>
                                <span className="tn-nums text-ink-faint">
                                    冷静期截止于 {formatDecisionDateTime(item.cooldown_until, timeZone)}
                                </span>
                            </Link>
                        ))}
                    </div>
                </section>
            )}

            {/* Current week impulses due for review */}
            {dueThisWeek.length > 0 && (
                <section
                    aria-label="本周待复核冲动"
                    className="space-y-3 rounded-lg border border-line bg-panel p-5 shadow-panel dark:shadow-none"
                >
                    <div>
                        <h2 className="text-base font-semibold text-ink">
                            本周到期 · 待复核冲动（<span className="tn-nums">{dueThisWeek.length}</span> 条）
                        </h2>
                        <p className="mt-1 text-xs text-ink-muted">
                            冷静期在本周内到期，建议点进去完成复核，不归档到上周。
                        </p>
                    </div>
                    <div className="space-y-2">
                        {dueThisWeek.map((item) => (
                            <Link
                                key={item.public_id}
                                href={`/decisions/${item.public_id}`}
                                className="flex flex-wrap items-center justify-between gap-2 rounded-md border border-line bg-canvas px-3 py-2.5 text-xs transition-colors hover:border-line-strong"
                            >
                                <span className="font-medium text-ink">
                                    <span className="font-mono">{item.symbol}</span> · {getIntendedActionLabel(item.intended_action)}
                                </span>
                                <StatusPill tone="review">去复核</StatusPill>
                            </Link>
                        ))}
                    </div>
                </section>
            )}

            {/* Trades & pending reasons */}
            <section
                aria-label="本周成交与待补理由"
                className="space-y-3 rounded-lg border border-line bg-panel p-5 shadow-panel dark:shadow-none"
            >
                <div className="flex flex-wrap items-center justify-between gap-2">
                    <div>
                        <h2 className="text-base font-semibold text-ink">本周成交与待补理由</h2>
                        <p className="mt-0.5 text-xs text-ink-muted">
                            待补理由指操作理由、失效条件、退出计划三项皆为空的有效成交。
                        </p>
                    </div>
                    <Link href="/positions" className="text-xs font-medium text-ink-muted underline underline-offset-4 hover:text-ink">
                        查看交易列表
                    </Link>
                </div>

                {data.trades.length === 0 ? (
                    <p className="text-xs text-ink-muted">本周没有已入账的有效成交。</p>
                ) : (
                    <div className="space-y-2">
                        {data.trades.map((trade) => {
                            const isPendingReason = data.pending_reasons.some(
                                (item) => item.position_event_public_id === trade.position_event_public_id,
                            )
                            return (
                                <Link
                                    key={trade.position_event_public_id}
                                    href={`/positions/${trade.trading_position_public_id}`}
                                    className="flex flex-wrap items-center justify-between gap-2 rounded-md border border-line bg-canvas px-3 py-2 text-xs transition-colors hover:border-line-strong"
                                >
                                    <div className="flex flex-wrap items-center gap-2">
                                        <span className="font-mono font-semibold text-ink">{trade.symbol}</span>
                                        <span className="text-ink-muted">{getTradeEventTypeLabel(trade.event_type)}</span>
                                        {trade.account_name && <span className="text-ink-faint">{trade.account_name}</span>}
                                        {isPendingReason && <StatusPill tone="warning">待补理由</StatusPill>}
                                    </div>
                                    <span className="tn-nums text-ink-faint">
                                        {formatDecisionDateTime(trade.event_time, timeZone)}
                                    </span>
                                </Link>
                            )
                        })}
                    </div>
                )}

                {thisWeekImpulseTotal > 0 && (
                    <div className="border-t border-line pt-3">
                        <p className="text-xs font-semibold text-ink-soft">本周新建冲动按状态分布</p>
                        <div className="mt-2 flex flex-wrap gap-2">
                            {Object.entries(thisWeekImpulseByState).map(([state, count]) => {
                                if (!count) return null
                                const meta = getDisplayStateMeta(state as ImpulseDisplayState)
                                return (
                                    <span
                                        key={state}
                                        className="tn-nums inline-flex items-center gap-1.5 rounded-full border border-line bg-canvas px-2.5 py-1 text-xs text-ink-soft"
                                    >
                                        <span>{meta.label}</span>
                                        <span className="font-mono font-semibold text-ink">{count}</span>
                                    </span>
                                )
                            })}
                        </div>
                    </div>
                )}
            </section>

            {/* Open positions + latest snapshots + unbooked notice */}
            <section
                aria-label="已记录持仓与账户快照"
                className="space-y-4 rounded-lg border border-line bg-panel p-5 shadow-panel dark:shadow-none"
            >
                <div className="flex flex-wrap items-center justify-between gap-2">
                    <h2 className="text-base font-semibold text-ink">已记录持仓与最新账户快照</h2>
                    <Link href="/assets" className="text-xs font-medium text-ink-muted underline underline-offset-4 hover:text-ink">
                        更新账户净资产
                    </Link>
                </div>

                <Callout kind="info" title="未入账范围提示">
                    <p>
                        {data.unbooked.note || UNBOOKED_FALLBACK_NOTE}。当前有{' '}
                        <span className="tn-nums font-semibold text-ink">{data.unbooked.pending_link_count}</span> 条「已执行 · 待关联」冲动。
                    </p>
                </Callout>

                <div className="grid gap-4 md:grid-cols-2">
                    {/* Open positions */}
                    <div className="space-y-2">
                        <h3 className="text-xs font-semibold text-ink-soft">
                            已记录未平仓（<span className="tn-nums">{data.open_positions.length}</span>）
                        </h3>
                        {data.open_positions.length === 0 ? (
                            <p className="text-xs text-ink-muted">当前无已记录的未平仓持仓。</p>
                        ) : (
                            <div className="space-y-1.5">
                                {data.open_positions.map((pos) => (
                                    <Link
                                        key={pos.public_id}
                                        href={`/positions/${pos.public_id}`}
                                        className="flex flex-wrap items-center justify-between gap-2 rounded-md border border-line bg-canvas px-3 py-2 text-xs transition-colors hover:border-line-strong"
                                    >
                                        <span className="font-mono font-semibold text-ink">{pos.symbol}</span>
                                        <span className="text-ink-muted">
                                            {pos.side === 'SHORT' ? '空头' : '多头'}
                                            {pos.account_name ? ` · ${pos.account_name}` : ''}
                                        </span>
                                    </Link>
                                ))}
                            </div>
                        )}
                    </div>

                    {/* Latest account valuation snapshots */}
                    <div className="space-y-2">
                        <h3 className="text-xs font-semibold text-ink-soft">最新账户净资产快照（只读）</h3>
                        {!data.latest_snapshots || data.latest_snapshots.accounts.length === 0 ? (
                            <p className="text-xs text-ink-muted">尚未添加账户或记录净资产快照。</p>
                        ) : (
                            <div className="space-y-1.5">
                                {data.latest_snapshots.accounts.map((acc) => (
                                    <div
                                        key={acc.public_id}
                                        className="rounded-md border border-line bg-canvas px-3 py-2 text-xs"
                                    >
                                        <div className="flex flex-wrap items-center justify-between gap-2">
                                            <span className="font-medium text-ink">{acc.name}</span>
                                            {acc.latest ? (
                                                <span className="tn-nums font-mono font-semibold text-ink">
                                                    {formatDecimalString(acc.latest.amount)} {acc.latest.currency}
                                                </span>
                                            ) : (
                                                <span className="text-ink-faint">未记录</span>
                                            )}
                                        </div>
                                        {acc.latest && (
                                            <p className="tn-nums mt-0.5 text-[11px] text-ink-faint">
                                                截至 {formatDecisionDateTime(acc.latest.as_of, timeZone)}
                                                {acc.stale ? ' · 已超过一周未更新' : ''}
                                            </p>
                                        )}
                                    </div>
                                ))}
                            </div>
                        )}
                    </div>
                </div>
            </section>

            {/* Journal entries & Finhub post-market checks (read-only) */}
            <section
                aria-label="本周随笔与 Finhub 盘后核对"
                className="grid gap-4 md:grid-cols-2"
            >
                <div className="space-y-2.5 rounded-lg border border-line bg-panel p-5 shadow-panel dark:shadow-none">
                    <div className="flex items-center justify-between gap-2">
                        <h2 className="text-sm font-semibold text-ink">
                            本周随笔（<span className="tn-nums">{data.journal_entries_count}</span> 篇）
                        </h2>
                        <Link href="/daily" className="text-xs text-ink-muted underline underline-offset-4 hover:text-ink">
                            日历与随笔
                        </Link>
                    </div>
                    {data.journal_entries.length === 0 ? (
                        <p className="text-xs text-ink-muted">本周尚无随笔记录。</p>
                    ) : (
                        <div className="space-y-2">
                            {data.journal_entries.map((entry) => (
                                <div key={entry.id} className="rounded-md border border-line bg-canvas p-2.5 text-xs">
                                    <p className="tn-nums font-mono text-[11px] text-ink-faint">{entry.date}</p>
                                    <p className="mt-1 break-words text-ink-soft">
                                        {entry.excerpt || '（无正文摘要）'}
                                    </p>
                                </div>
                            ))}
                        </div>
                    )}
                </div>

                <div className="space-y-2.5 rounded-lg border border-line bg-panel p-5 shadow-panel dark:shadow-none">
                    <div className="flex items-center justify-between gap-2">
                        <h2 className="text-sm font-semibold text-ink">
                            Finhub 盘后核对（<span className="tn-nums">{data.finhub_checks.length}</span> 条）
                        </h2>
                        <Link href="/research" className="text-xs text-ink-muted underline underline-offset-4 hover:text-ink">
                            研究归档
                        </Link>
                    </div>
                    {data.finhub_checks.length === 0 ? (
                        <p className="text-xs text-ink-muted">本周尚无 Finhub 执行核对记录。</p>
                    ) : (
                        <div className="space-y-2">
                            {data.finhub_checks.map((item) => (
                                <Link
                                    key={item.public_id}
                                    href={`/research/${item.brief_id}`}
                                    className="block rounded-md border border-line bg-canvas p-2.5 text-xs transition-colors hover:border-line-strong"
                                >
                                    <div className="flex flex-wrap items-center justify-between gap-1">
                                        <span className="font-medium text-ink">
                                            {item.subject_label || item.brief_id}
                                        </span>
                                        <span className="tn-nums text-[11px] text-ink-faint">
                                            {formatDecisionDateTime(item.checked_at, timeZone)}
                                        </span>
                                    </div>
                                    {item.next_improvement && (
                                        <p className="mt-1 break-words text-ink-soft">
                                            下次改进：{item.next_improvement}
                                        </p>
                                    )}
                                </Link>
                            ))}
                            {finhubNextImprovements.length > 0 && (
                                <p className="tn-nums text-[11px] text-ink-faint">
                                    以上有 {finhubNextImprovements.length} 条填写了「下次改进」，可参考设为本周唯一活跃改进项。
                                </p>
                            )}
                        </div>
                    )}
                </div>
            </section>
        </div>
    )
}
