'use client'

import Link from 'next/link'
import { useState } from 'react'
import { useQuery, useQueryClient } from '@tanstack/react-query'
import { CalendarCheck2, RefreshCcw } from 'lucide-react'

import { useAuth } from '@/contexts/AuthContext'
import { DecisionExportButton } from '@/components/decisions/DecisionExportButton'
import { DecisionsSectionTabs } from '@/components/decisions/DecisionsSectionTabs'
import { ImprovementCard } from '@/components/decisions/ImprovementCard'
import { WeeklyVersionHistoryDrawer } from '@/components/decisions/VersionHistory'
import { WeeklyCheckForm } from '@/components/decisions/WeeklyCheckForm'
import { WeeklySummary } from '@/components/decisions/WeeklySummary'
import { Button } from '@/components/ui/Button'
import { Callout } from '@/components/ui/Callout'
import { EmptyStatePanel } from '@/components/ui/EmptyStatePanel'
import { PageFrame } from '@/components/ui/PageFrame'
import { LoadingState } from '@/components/ui/Spinner'
import { StatusPill } from '@/components/ui/StatusPill'
import { decisionsAPI, type WeeklyCheckDetail } from '@/lib/api/decisions'
import {
    formatDecisionApiError,
    formatDecisionDateTime,
    formatWeekRangeLabel,
} from '@/lib/adapters/decisions'

export default function DecisionsWeeklyPage() {
    const { token, user } = useAuth()
    const queryClient = useQueryClient()
    const timeZone = user?.timezone || 'UTC'

    const [notice, setNotice] = useState('')
    const [weekClosedNotice, setWeekClosedNotice] = useState(false)
    const [exportError, setExportError] = useState('')
    const [versionDrawerCheck, setVersionDrawerCheck] = useState<WeeklyCheckDetail | null>(null)
    const [editingPastCheck, setEditingPastCheck] = useState<WeeklyCheckDetail | null>(null)

    const currentQuery = useQuery({
        queryKey: ['decisions-weekly-current', token],
        queryFn: () => decisionsAPI.getWeeklyCurrent(token!),
        enabled: !!token,
    })

    const historyQuery = useQuery({
        queryKey: ['decisions-weekly-history', token],
        queryFn: () => decisionsAPI.listWeekly(token!, { limit: 12 }),
        enabled: !!token,
    })

    const refreshWeekly = (message?: string) => {
        if (message !== undefined) setNotice(message)
        setExportError('')
        void queryClient.invalidateQueries({ queryKey: ['decisions-weekly-current'] })
        void queryClient.invalidateQueries({ queryKey: ['decisions-weekly-history'] })
        void queryClient.invalidateQueries({ queryKey: ['decisions-improvements'] })
        void queryClient.invalidateQueries({ queryKey: ['decisions-impulses'] })
        void queryClient.invalidateQueries({ queryKey: ['decisions-impulses-open'] })
    }

    const handleWeekClosed = () => {
        setWeekClosedNotice(true)
        setNotice('')
        refreshWeekly()
    }

    const data = currentQuery.data
    const history = historyQuery.data ?? []

    return (
        <PageFrame density="normal">
            <div className="space-y-6">
                <DecisionsSectionTabs active="weekly" />

                <header className="flex flex-col gap-4 md:flex-row md:items-end md:justify-between">
                    <div className="min-w-0 max-w-2xl">
                        <div className="inline-flex items-center gap-2 rounded-full bg-ink px-3 py-1.5 text-xs font-semibold text-canvas">
                            <CalendarCheck2 className="h-3.5 w-3.5" />
                            零成交周检
                        </div>
                        <h1 className="tn-display mt-3 text-3xl font-semibold tracking-tight text-ink">
                            每周纪律检查
                        </h1>
                        <p className="tn-nums mt-2 text-sm text-ink-muted">
                            {data
                                ? `当前周：${formatWeekRangeLabel(data.week.week_start, data.week.timezone)}`
                                : '按服务器与个人时区计算当前周范围。'}
                        </p>
                    </div>

                    <div className="flex shrink-0 flex-wrap items-center gap-2">
                        <DecisionExportButton
                            token={token}
                            onError={setExportError}
                            onSuccess={(msg) => {
                                setWeekClosedNotice(false)
                                setNotice(msg)
                            }}
                        />
                        <Button
                            type="button"
                            size="sm"
                            variant="outline"
                            onClick={() => {
                                setWeekClosedNotice(false)
                                refreshWeekly('')
                            }}
                            disabled={currentQuery.isFetching}
                        >
                            <RefreshCcw className="h-3.5 w-3.5" />
                            刷新
                        </Button>
                    </div>
                </header>

                {!user?.timezone && (
                    <Callout kind="warning" title="需要先确认个人时区">
                        请先到 <Link href="/settings" className="underline underline-offset-2">设置</Link> 确认个人时区后再进行周检。
                    </Callout>
                )}

                {weekClosedNotice && (
                    <div role="alert">
                        <Callout kind="warning" title="这一周已结束">
                            你打开页面时的那一周已经跨周关闭，已为你刷新到最新一周。不会悄悄写入新的一周。
                        </Callout>
                    </div>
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

                {currentQuery.isPending && <LoadingState label="正在汇总本周数据…" />}

                {currentQuery.error && (
                    <EmptyStatePanel
                        title="本周周检汇总暂时无法加载"
                        detail={formatDecisionApiError(currentQuery.error)}
                        action={<Button variant="secondary" onClick={() => currentQuery.refetch()}>重试</Button>}
                    />
                )}

                {data && token && (
                    <>
                        {/* Current active improvement */}
                        <ImprovementCard
                            activeImprovement={data.active_improvement}
                            token={token}
                            timeZone={data.week.timezone || timeZone}
                            onUpdated={() => refreshWeekly('活跃改进项已更新。')}
                        />

                        {/* Weekly summary sections + overdue archive */}
                        <WeeklySummary
                            data={data}
                            token={token}
                            timeZone={data.week.timezone || timeZone}
                            onArchived={(count) => {
                                setWeekClosedNotice(false)
                                refreshWeekly(`已一键归档 ${count} 条过期未复核冲动。`)
                            }}
                            onWeekClosed={handleWeekClosed}
                        />

                        {/* Weekly check create / quick complete / revise / withdraw / restore */}
                        <WeeklyCheckForm
                            data={data}
                            token={token}
                            timeZone={data.week.timezone || timeZone}
                            onSaved={(msg) => {
                                setWeekClosedNotice(false)
                                refreshWeekly(msg)
                            }}
                            onWeekClosed={handleWeekClosed}
                            onOpenVersions={setVersionDrawerCheck}
                        />
                    </>
                )}

                {/* Past weekly checks history (including missing weeks = 未周检) */}
                <section aria-label="周检历史" className="space-y-3">
                    <div className="flex flex-wrap items-center justify-between gap-2">
                        <div>
                            <h2 className="text-base font-semibold text-ink">最近周检历史</h2>
                            <p className="mt-0.5 text-xs text-ink-muted">
                                断更的周如实标为「未周检」，不提供补建以往周检；已有周检可随时修订、撤回或恢复。
                            </p>
                        </div>
                    </div>

                    {historyQuery.isPending && (
                        <p className="text-xs text-ink-muted">正在加载周检历史…</p>
                    )}

                    {historyQuery.error && (
                        <Callout kind="error">
                            周检历史加载失败：{formatDecisionApiError(historyQuery.error)}
                        </Callout>
                    )}

                    {!historyQuery.isPending && !historyQuery.error && history.length > 0 && (
                        <div className="space-y-2.5">
                            {history.map((entry) => {
                                const check = entry.check
                                const isCurrentWeek = data?.week.week_start === entry.week.week_start
                                const label = formatWeekRangeLabel(entry.week.week_start, entry.week.timezone)
                                return (
                                    <article
                                        key={entry.week.week_start}
                                        className="space-y-2 rounded-lg border border-line bg-panel p-4"
                                    >
                                        <div className="flex flex-wrap items-center justify-between gap-2">
                                            <div className="flex flex-wrap items-center gap-2">
                                                <span className="tn-nums text-sm font-semibold text-ink">{label}</span>
                                                {isCurrentWeek && <StatusPill tone="neutral">本周</StatusPill>}
                                                {check ? (
                                                    <>
                                                        <StatusPill tone={check.current.status === 'WITHDRAWN' ? 'warning' : 'review'}>
                                                            {check.current.status === 'WITHDRAWN' ? '已撤回' : '已完成'}
                                                        </StatusPill>
                                                        <StatusPill tone="neutral">
                                                            {check.current.completion_mode === 'QUICK_NO_CHANGE' ? '零成交一键完成' : '完整周检'}
                                                        </StatusPill>
                                                    </>
                                                ) : (
                                                    <StatusPill tone="neutral">未周检</StatusPill>
                                                )}
                                            </div>

                                            {check && !isCurrentWeek && (
                                                <div className="flex flex-wrap gap-2">
                                                    <Button
                                                        type="button"
                                                        size="sm"
                                                        variant="outline"
                                                        onClick={() => setVersionDrawerCheck(check)}
                                                    >
                                                        版本（<span className="tn-nums">{check.versions.length}</span>）
                                                    </Button>
                                                    <Button
                                                        type="button"
                                                        size="sm"
                                                        variant="ghost"
                                                        onClick={() => setEditingPastCheck(
                                                            editingPastCheck?.public_id === check.public_id ? null : check,
                                                        )}
                                                    >
                                                        {editingPastCheck?.public_id === check.public_id ? '收起管理' : '修订 / 撤回 / 恢复'}
                                                    </Button>
                                                </div>
                                            )}
                                        </div>

                                        {check ? (
                                            <div className="space-y-1 text-xs text-ink-muted">
                                                <p className="tn-nums text-[11px] text-ink-faint">
                                                    第 {check.current.version_no} 版 · 更新于 {formatDecisionDateTime(check.current.recorded_at, entry.week.timezone || timeZone)}
                                                </p>
                                                {check.current.went_well && (
                                                    <p className="break-words text-ink-soft">做对：{check.current.went_well}</p>
                                                )}
                                                {check.current.recurring_issue && (
                                                    <p className="break-words text-ink-soft">重复问题：{check.current.recurring_issue}</p>
                                                )}
                                            </div>
                                        ) : (
                                            <p className="text-xs text-ink-faint">该周未提交周检。</p>
                                        )}

                                        {check && editingPastCheck?.public_id === check.public_id && data && token && (
                                            <div className="pt-2">
                                                <WeeklyCheckForm
                                                    data={{ ...data, week: entry.week, check }}
                                                    token={token}
                                                    timeZone={entry.week.timezone || timeZone}
                                                    onSaved={(msg) => {
                                                        setEditingPastCheck(null)
                                                        refreshWeekly(msg)
                                                    }}
                                                    onWeekClosed={handleWeekClosed}
                                                    onOpenVersions={setVersionDrawerCheck}
                                                />
                                            </div>
                                        )}
                                    </article>
                                )
                            })}
                        </div>
                    )}
                </section>

                <footer className="border-t border-line pt-4 text-xs text-ink-faint">
                    周边界完全由服务器按你的个人时区计算，保存时仅冻结计数与公开 ID，不改动交易或账户记录。
                </footer>

                {versionDrawerCheck && (
                    <WeeklyVersionHistoryDrawer
                        open={!!versionDrawerCheck}
                        onOpenChange={(open) => {
                            if (!open) setVersionDrawerCheck(null)
                        }}
                        weekLabel={formatWeekRangeLabel(versionDrawerCheck.week.week_start, versionDrawerCheck.week.timezone)}
                        versions={versionDrawerCheck.versions}
                        timeZone={versionDrawerCheck.week.timezone || timeZone}
                    />
                )}
            </div>
        </PageFrame>
    )
}
