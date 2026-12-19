'use client'

import Link from 'next/link'
import { useState } from 'react'
import { useQuery, useQueryClient } from '@tanstack/react-query'
import { CalendarCheck2, Compass, RefreshCcw, Timer } from 'lucide-react'

import { useAuth } from '@/contexts/AuthContext'
import { DecisionExportButton } from '@/components/decisions/DecisionExportButton'
import { DecisionsSectionTabs } from '@/components/decisions/DecisionsSectionTabs'
import { ImprovementCard } from '@/components/decisions/ImprovementCard'
import { Button } from '@/components/ui/Button'
import { Callout } from '@/components/ui/Callout'
import { EmptyStatePanel } from '@/components/ui/EmptyStatePanel'
import { Input } from '@/components/ui/Input'
import { PageFrame } from '@/components/ui/PageFrame'
import { LoadingState } from '@/components/ui/Spinner'
import { StatusPill } from '@/components/ui/StatusPill'
import {
    decisionsAPI,
    type ImpulseStatus,
} from '@/lib/api/decisions'
import {
    formatCooldownRemaining,
    formatDecisionApiError,
    formatDecisionDateTime,
    formatDecimalString,
    formatWeekRangeLabel,
    getDisplayStateMeta,
    getIntendedActionLabel,
    getMarketLabel,
    getTriggerTypeLabel,
    splitWeeklyImpulsesDue,
} from '@/lib/adapters/decisions'
import { cn } from '@/lib/cn'

const STATUS_FILTERS: ReadonlyArray<{ value: '' | ImpulseStatus; label: string }> = [
    { value: '', label: '全部' },
    { value: 'OPEN', label: '冷静中 / 待复核' },
    { value: 'ABANDONED', label: '已放弃' },
    { value: 'EXECUTED', label: '已执行' },
    { value: 'EXECUTED_PENDING_LINK', label: '待关联' },
    { value: 'ARCHIVED_UNREVIEWED', label: '已归档' },
    { value: 'WITHDRAWN', label: '已撤回' },
]

export default function DecisionsHomePage() {
    const { token, user } = useAuth()
    const queryClient = useQueryClient()
    const timeZone = user?.timezone || 'UTC'

    const [statusFilter, setStatusFilter] = useState<'' | ImpulseStatus>('')
    const [symbolFilter, setSymbolFilter] = useState('')
    const [notice, setNotice] = useState('')
    const [exportError, setExportError] = useState('')

    const impulsesQuery = useQuery({
        queryKey: ['decisions-impulses', token, statusFilter, symbolFilter.trim().toUpperCase()],
        queryFn: () => decisionsAPI.listImpulses(token!, {
            status: statusFilter || undefined,
            symbol: symbolFilter.trim() || undefined,
            limit: 40,
        }),
        enabled: !!token,
    })

    const activeOpenQuery = useQuery({
        queryKey: ['decisions-impulses-open', token],
        queryFn: () => decisionsAPI.listImpulses(token!, { status: 'OPEN', limit: 30 }),
        enabled: !!token,
    })

    const weeklyQuery = useQuery({
        queryKey: ['decisions-weekly-current', token],
        queryFn: () => decisionsAPI.getWeeklyCurrent(token!),
        enabled: !!token,
    })

    const improvementsQuery = useQuery({
        queryKey: ['decisions-improvements', token],
        queryFn: () => decisionsAPI.listImprovements(token!),
        enabled: !!token,
    })

    const refreshAll = () => {
        setNotice('')
        setExportError('')
        void queryClient.invalidateQueries({ queryKey: ['decisions-impulses'] })
        void queryClient.invalidateQueries({ queryKey: ['decisions-impulses-open'] })
        void queryClient.invalidateQueries({ queryKey: ['decisions-weekly-current'] })
        void queryClient.invalidateQueries({ queryKey: ['decisions-improvements'] })
    }

    const openImpulses = activeOpenQuery.data ?? []
    const awaitingReview = openImpulses.filter((item) => item.display_state === 'AWAITING_REVIEW')
    const coolingImpulses = openImpulses.filter((item) => item.display_state === 'COOLING')
    const weekly = weeklyQuery.data
    const weeklyDue = weekly
        ? splitWeeklyImpulsesDue(weekly)
        : null
    const activeImprovement = improvementsQuery.data?.active ?? weekly?.active_improvement ?? null

    return (
        <PageFrame density="normal">
            <div className="space-y-6">
                <DecisionsSectionTabs active="home" />

                <header className="flex flex-col gap-4 md:flex-row md:items-end md:justify-between">
                    <div className="min-w-0 max-w-2xl">
                        <div className="inline-flex items-center gap-2 rounded-full bg-ink px-3 py-1.5 text-xs font-semibold text-canvas">
                            <Compass className="h-3.5 w-3.5" />
                            决策日志
                        </div>
                        <h1 className="tn-display mt-3 text-3xl font-semibold tracking-tight text-ink">
                            先停一下，再回看决定
                        </h1>
                        <p className="mt-2 text-sm leading-6 text-ink-muted">
                            记下当下的交易冲动与冷静期复核，每周做一次零成交也能完成的纪律检查。
                        </p>
                    </div>

                    <div className="flex shrink-0 flex-wrap items-center gap-2">
                        <Button asChild>
                            <Link href="/decisions/new">
                                <Timer className="h-4 w-4" />
                                记冲动
                            </Link>
                        </Button>
                        <Button asChild variant="secondary">
                            <Link href="/decisions/weekly">
                                <CalendarCheck2 className="h-4 w-4" />
                                本周周检
                            </Link>
                        </Button>
                        <DecisionExportButton
                            token={token}
                            onError={setExportError}
                            onSuccess={setNotice}
                        />
                        <Button
                            type="button"
                            variant="outline"
                            size="sm"
                            onClick={refreshAll}
                            disabled={impulsesQuery.isFetching}
                        >
                            <RefreshCcw className="h-3.5 w-3.5" />
                            刷新
                        </Button>
                    </div>
                </header>

                {!user?.timezone && (
                    <Callout kind="warning" title="需要先确认个人时区">
                        周边界与冲动时间按你的个人时区计算，请先到{' '}
                        <Link href="/settings" className="underline underline-offset-2">设置</Link> 确认时区。
                    </Callout>
                )}

                {notice && (
                    <p role="status" className="rounded-md border border-line bg-panel-subtle px-4 py-2.5 text-xs text-ink">
                        {notice}
                    </p>
                )}

                {exportError && (
                    <div role="alert">
                        <Callout kind="error">{exportError}</Callout>
                    </div>
                )}

                {/* Active improvement + Weekly check entry */}
                <div className="grid gap-4 lg:grid-cols-2">
                    {token && (
                        <ImprovementCard
                            activeImprovement={activeImprovement}
                            token={token}
                            timeZone={timeZone}
                            onUpdated={refreshAll}
                            showWeeklyLink
                        />
                    )}

                    <section
                        aria-label="本周周检入口"
                        className="flex flex-col justify-between gap-4 rounded-lg border border-line bg-panel p-5 shadow-panel dark:shadow-none"
                    >
                        <div className="space-y-2">
                            <div className="flex flex-wrap items-center justify-between gap-2">
                                <p className="text-[11px] font-semibold uppercase tracking-[0.16em] text-ink-faint">
                                    每周纪律检查
                                </p>
                                {weekly?.check ? (
                                    <StatusPill tone={weekly.check.current.status === 'WITHDRAWN' ? 'warning' : 'review'}>
                                        {weekly.check.current.status === 'WITHDRAWN' ? '本周已撤回' : '本周已完成'}
                                    </StatusPill>
                                ) : (
                                    <StatusPill tone="neutral">本周待周检</StatusPill>
                                )}
                            </div>
                            <h2 className="text-base font-semibold text-ink">零成交周检</h2>
                            {weekly ? (
                                <>
                                    <p className="tn-nums text-xs text-ink-muted">
                                        {formatWeekRangeLabel(weekly.week.week_start, weekly.week.timezone)}
                                    </p>
                                    <p className="tn-nums text-xs leading-5 text-ink-soft">
                                        本周成交 {weekly.trades.length} 笔（待补理由 {weekly.pending_reasons.length} 笔）·
                                        过期未复核 {weeklyDue?.overdue.length ?? 0} 条 ·
                                        本周待复核 {weeklyDue?.currentWeek.length ?? 0} 条
                                    </p>
                                </>
                            ) : weeklyQuery.error ? (
                                <p className="text-xs text-ink-muted">
                                    本周周检汇总暂无法读取：{formatDecisionApiError(weeklyQuery.error)}
                                </p>
                            ) : (
                                <p className="text-xs text-ink-muted">正在读取本周周检摘要…</p>
                            )}
                        </div>

                        <div>
                            <Button asChild size="sm" variant="secondary">
                                <Link href="/decisions/weekly">
                                    {weekly?.check ? '查看或修订本周周检' : '进入本周周检'}
                                </Link>
                            </Button>
                        </div>
                    </section>
                </div>

                {/* Actionable: Awaiting review & Cooling impulses */}
                {(awaitingReview.length > 0 || coolingImpulses.length > 0) && (
                    <section aria-label="待复核与冷静中的冲动" className="space-y-3">
                        <div className="flex flex-wrap items-center justify-between gap-2">
                            <h2 className="text-base font-semibold text-ink">
                                待复核与冷静中（<span className="tn-nums">{openImpulses.length}</span>）
                            </h2>
                            <span className="text-xs text-ink-faint">冷静期结束即可复核；已执行的也可以随时补录关联</span>
                        </div>

                        <div className="grid gap-3 md:grid-cols-2">
                            {[...awaitingReview, ...coolingImpulses].map((item) => {
                                const stateMeta = getDisplayStateMeta(item.display_state)
                                return (
                                    <Link
                                        key={item.public_id}
                                        href={`/decisions/${item.public_id}`}
                                        className="flex flex-col justify-between gap-3 rounded-lg border border-line bg-panel p-4 shadow-panel transition-colors hover:border-line-strong dark:shadow-none"
                                    >
                                        <div className="space-y-1.5">
                                            <div className="flex flex-wrap items-center justify-between gap-2">
                                                <div className="flex flex-wrap items-center gap-1.5">
                                                    <span className="font-mono text-base font-semibold text-ink">
                                                        {item.symbol}
                                                    </span>
                                                    <span className="text-xs text-ink-faint">{getMarketLabel(item.market)}</span>
                                                    {item.entry_mode === 'BACKFILL' && (
                                                        <StatusPill tone="warning">补记</StatusPill>
                                                    )}
                                                </div>
                                                <StatusPill tone={stateMeta.tone}>{stateMeta.label}</StatusPill>
                                            </div>
                                            <p className="text-xs text-ink-soft">
                                                想做：{getIntendedActionLabel(item.intended_action)} · 触发：{getTriggerTypeLabel(item.trigger_type)}
                                            </p>
                                            {item.seen_price && (
                                                <p className="tn-nums text-xs text-ink-muted">
                                                    看到价：<span className="font-mono">{formatDecimalString(item.seen_price.price)} {item.seen_price.currency}</span>
                                                </p>
                                            )}
                                        </div>

                                        <div className="tn-nums flex flex-wrap items-center justify-between gap-2 border-t border-line pt-2.5 text-[11px] text-ink-faint">
                                            <span>
                                                {item.display_state === 'COOLING'
                                                    ? formatCooldownRemaining(item.cooldown_until)
                                                    : `冷静期已于 ${formatDecisionDateTime(item.cooldown_until, timeZone)} 结束`}
                                            </span>
                                            <span className="font-medium text-ink-soft">
                                                {item.display_state === 'AWAITING_REVIEW' ? '去复核 →' : '查看详情 →'}
                                            </span>
                                        </div>
                                    </Link>
                                )
                            })}
                        </div>
                    </section>
                )}

                {/* Recent impulses list */}
                <section aria-label="最近冲动记录" className="space-y-3">
                    <div className="flex flex-col gap-3 sm:flex-row sm:items-center sm:justify-between">
                        <h2 className="text-base font-semibold text-ink">最近冲动</h2>
                        <div className="w-full sm:w-52">
                            <Input
                                value={symbolFilter}
                                onChange={(e) => setSymbolFilter(e.target.value)}
                                placeholder="按标的筛选（如 NVDA）"
                                aria-label="按标的筛选冲动"
                                className="h-9 font-mono text-xs uppercase"
                            />
                        </div>
                    </div>

                    <div className="flex flex-wrap gap-1.5" role="group" aria-label="按状态筛选冲动">
                        {STATUS_FILTERS.map((item) => (
                            <button
                                key={item.value || 'ALL'}
                                type="button"
                                onClick={() => setStatusFilter(item.value)}
                                className={cn(
                                    'rounded-full border px-3 py-1 text-xs font-medium transition-colors',
                                    statusFilter === item.value
                                        ? 'border-ink bg-ink text-canvas'
                                        : 'border-line bg-panel text-ink-muted hover:border-line-strong hover:text-ink',
                                )}
                            >
                                {item.label}
                            </button>
                        ))}
                    </div>

                    {impulsesQuery.isPending && <LoadingState label="正在读取冲动记录…" />}

                    {impulsesQuery.error && (
                        <Callout kind="error">
                            读取冲动列表失败：{formatDecisionApiError(impulsesQuery.error)}
                        </Callout>
                    )}

                    {!impulsesQuery.isPending && !impulsesQuery.error && (impulsesQuery.data?.length ?? 0) === 0 && (
                        <EmptyStatePanel
                            title={statusFilter || symbolFilter.trim() ? '当前筛选下没有冲动记录' : '还没有冲动记录'}
                            detail={statusFilter || symbolFilter.trim()
                                ? '尝试清空标的或切换状态筛选。'
                                : '下次盘中突然想追买或恐慌止损时，先花 30 秒记下来，给决定留一段冷静期。'}
                            action={
                                statusFilter || symbolFilter.trim() ? (
                                    <Button
                                        variant="secondary"
                                        onClick={() => {
                                            setStatusFilter('')
                                            setSymbolFilter('')
                                        }}
                                    >
                                        重置筛选
                                    </Button>
                                ) : (
                                    <Button asChild>
                                        <Link href="/decisions/new">记下第一条冲动</Link>
                                    </Button>
                                )
                            }
                        />
                    )}

                    {!impulsesQuery.isPending && impulsesQuery.data && impulsesQuery.data.length > 0 && (
                        <div className="space-y-2.5">
                            {impulsesQuery.data.map((item) => {
                                const stateMeta = getDisplayStateMeta(item.display_state)
                                return (
                                    <Link
                                        key={item.public_id}
                                        href={`/decisions/${item.public_id}`}
                                        className="block rounded-lg border border-line bg-panel p-4 transition-colors hover:border-line-strong"
                                    >
                                        <div className="flex flex-wrap items-center justify-between gap-2">
                                            <div className="flex flex-wrap items-center gap-2">
                                                <span className="font-mono text-sm font-semibold text-ink">
                                                    {item.symbol}
                                                </span>
                                                <span className="text-xs text-ink-faint">{getMarketLabel(item.market)}</span>
                                                <span className="text-xs text-ink-soft">
                                                    {getIntendedActionLabel(item.intended_action)} · {getTriggerTypeLabel(item.trigger_type)}
                                                </span>
                                                {item.entry_mode === 'BACKFILL' && (
                                                    <StatusPill tone="warning">补记</StatusPill>
                                                )}
                                                {item.is_late_reviewed && (
                                                    <StatusPill tone="neutral">迟到复核</StatusPill>
                                                )}
                                            </div>
                                            <StatusPill tone={stateMeta.tone}>{stateMeta.label}</StatusPill>
                                        </div>

                                        <div className="tn-nums mt-2 flex flex-wrap items-center gap-x-4 gap-y-1 text-xs text-ink-faint">
                                            <span>发生于 {formatDecisionDateTime(item.occurred_at, timeZone)}</span>
                                            <span>冷静期至 {formatDecisionDateTime(item.cooldown_until, timeZone)}</span>
                                            {item.seen_price && (
                                                <span>
                                                    看到价 <span className="font-mono text-ink-muted">{formatDecimalString(item.seen_price.price)} {item.seen_price.currency}</span>
                                                </span>
                                            )}
                                            <span>第 {item.version_no} 版</span>
                                        </div>
                                    </Link>
                                )
                            })}
                        </div>
                    )}
                </section>

                <footer className="border-t border-line pt-4 text-xs text-ink-faint">
                    决策记录与交易账本隔离，不会修改持仓、资金流水或账户净资产。时间按 {timeZone} 显示。
                </footer>
            </div>
        </PageFrame>
    )
}
