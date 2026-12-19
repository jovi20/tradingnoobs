'use client'

import { useState } from 'react'
import Link from 'next/link'
import { ArrowLeft, BookOpen, ExternalLink, RefreshCcw } from 'lucide-react'

import { useAuth } from '@/contexts/AuthContext'
import { useResearchIndex } from '@/hooks/useResearchFeed'
import type { ResearchSession, ResearchVerdictFilter } from '@/lib/api/research'
import {
    formatCoverageLabel,
    formatRevisionBadge,
    verdictToTone,
} from '@/lib/adapters/research'
import { cn } from '@/lib/cn'
import { Button } from '@/components/ui/Button'
import { EmptyStatePanel } from '@/components/ui/EmptyStatePanel'
import { PageFrame } from '@/components/ui/PageFrame'
import { LoadingState } from '@/components/ui/Spinner'
import { StatusPill } from '@/components/ui/StatusPill'
import { Surface } from '@/components/ui/Surface'
import { ResearchSectionTabs } from '@/components/research/ResearchSectionTabs'

const SESSION_FILTERS: { value: ResearchSession | 'all'; label: string }[] = [
    { value: 'all', label: '全部时段' },
    { value: 'morning', label: '晨报' },
    { value: 'preopen', label: '盘前' },
]

const VERDICT_FILTERS: { value: ResearchVerdictFilter | 'all'; label: string }[] = [
    { value: 'all', label: '全部状态' },
    { value: 'pending', label: '待核对' },
    { value: 'hit', label: '兑现' },
    { value: 'partial', label: '部分兑现' },
    { value: 'mixed', label: '一对一错' },
    { value: 'missed', label: '未兑现' },
    { value: 'falsified', label: '已证伪' },
    { value: 'read_only', label: '仅阅读旧文' },
]

export default function ResearchArchivePage() {
    const { token } = useAuth()
    const [session, setSession] = useState<ResearchSession | 'all'>('all')
    const [verdict, setVerdict] = useState<ResearchVerdictFilter | 'all'>('all')

    const { index, isLoading, isRefreshing, error, refresh } = useResearchIndex(token, {
        session: session === 'all' ? undefined : session,
        verdict: verdict === 'all' ? undefined : verdict,
    })

    if (isLoading) {
        return (
            <PageFrame>
                <div className="space-y-6">
                    <ResearchSectionTabs active="research" />
                    <LoadingState label="正在加载研究归档…" />
                </div>
            </PageFrame>
        )
    }

    const archiveBaseUrl = index?.archiveBaseUrl ?? 'https://finhub.101465.xyz'

    if (error || !index) {
        return (
            <PageFrame>
                <div className="space-y-6">
                    <ResearchSectionTabs active="research" />
                    <EmptyStatePanel
                        title="研究归档暂时无法加载"
                        detail={error ?? '请稍后重试，或直接打开 Finhub 原站阅读。'}
                        action={(
                            <div className="flex flex-wrap items-center justify-center gap-2">
                                <Button variant="secondary" onClick={() => refresh()}>重试</Button>
                                <Button asChild variant="secondary">
                                    <a href={archiveBaseUrl} target="_blank" rel="noreferrer">
                                        打开 Finhub 原站
                                        <ExternalLink className="h-3.5 w-3.5" />
                                    </a>
                                </Button>
                            </div>
                        )}
                    />
                </div>
            </PageFrame>
        )
    }

    return (
        <PageFrame>
            <div className="space-y-6">
                <ResearchSectionTabs active="research" />

                <header className="flex flex-col gap-4 md:flex-row md:items-end md:justify-between">
                    <div className="max-w-3xl">
                        <Link
                            href="/timeline"
                            className="inline-flex items-center gap-1.5 text-xs font-medium text-ink-muted transition-colors hover:text-ink"
                        >
                            <ArrowLeft className="h-3.5 w-3.5" />
                            返回时间线
                        </Link>
                        <div className="mt-3 flex flex-wrap items-center gap-2">
                            <span className="inline-flex items-center gap-1.5 rounded-full bg-ink px-3 py-1 text-xs font-semibold text-canvas">
                                <BookOpen className="h-3.5 w-3.5" />
                                Finhub 只读研究
                            </span>
                            {index.stale && <StatusPill tone="warning">使用上次缓存</StatusPill>}
                            {index.sourceRevisionShort && (
                                <span className="font-mono text-xs text-ink-faint">
                                    rev {index.sourceRevisionShort}
                                </span>
                            )}
                        </div>
                        <h1 className="tn-display mt-3 text-3xl font-semibold tracking-tight text-ink">
                            研究报告与判断归档
                        </h1>
                        <p className="mt-2 text-sm leading-6 text-ink-muted">
                            保留当时的判断、依据、证伪条件与 Finhub 独立核对结果。报告不可篡改，历史旧文缺字段时按原样标明。
                        </p>
                        {index.counts && (
                            <p className="tn-nums mt-2 text-xs text-ink-faint">
                                共 {index.counts.total} 份报告 · 含判断 {index.counts.withCall} 份 · 待核对 {index.counts.pendingReview} 份 · 仅阅读 {index.counts.readOnly} 份
                                {index.syncedLabel ? ` · 同步于 ${index.syncedLabel}` : ''}
                            </p>
                        )}
                    </div>

                    <div className="flex shrink-0 flex-wrap items-center gap-2 self-start md:self-auto">
                        <Button
                            variant="secondary"
                            onClick={() => refresh()}
                            disabled={isRefreshing}
                        >
                            <RefreshCcw className="h-4 w-4" />
                            {isRefreshing ? '刷新中…' : '刷新'}
                        </Button>
                        <Button asChild variant="secondary">
                            <a href={archiveBaseUrl} target="_blank" rel="noreferrer">
                                Finhub 原站
                                <ExternalLink className="h-4 w-4" />
                            </a>
                        </Button>
                    </div>
                </header>

                {index.errorMessage && (
                    <Surface className="border-warning/40 p-3.5 text-xs leading-5 text-ink-muted">
                        <span className="font-semibold text-warning">提示：</span>
                        {index.errorMessage}
                    </Surface>
                )}

                {index.status === 'UNCONFIGURED' || (index.status === 'UNAVAILABLE' && index.briefs.length === 0) ? (
                    <EmptyStatePanel
                        title={index.status === 'UNCONFIGURED' ? '尚未配置 Finhub 研究源' : '研究源暂时不可用'}
                        detail="研究加载失败不会影响时间线与记录交易。你可以直接前往 Finhub 原站阅读报告。"
                        action={(
                            <Button asChild>
                                <a href={archiveBaseUrl} target="_blank" rel="noreferrer">
                                    打开 Finhub 原站
                                    <ExternalLink className="h-4 w-4" />
                                </a>
                            </Button>
                        )}
                    />
                ) : (
                    <>
                        <div className="space-y-2.5">
                            <div className="flex flex-wrap items-center gap-1.5" role="group" aria-label="按时段筛选">
                                {SESSION_FILTERS.map((item) => (
                                    <button
                                        key={item.value}
                                        type="button"
                                        onClick={() => setSession(item.value)}
                                        className={cn(
                                            'rounded-full border px-3 py-1 text-xs font-medium transition-colors',
                                            session === item.value
                                                ? 'border-ink bg-ink text-canvas'
                                                : 'border-line bg-panel text-ink-muted hover:border-line-strong hover:text-ink',
                                        )}
                                    >
                                        {item.label}
                                    </button>
                                ))}
                            </div>

                            <div className="flex flex-wrap items-center gap-1.5" role="group" aria-label="按核对状态筛选">
                                {VERDICT_FILTERS.map((item) => (
                                    <button
                                        key={item.value}
                                        type="button"
                                        onClick={() => setVerdict(item.value)}
                                        className={cn(
                                            'rounded-full border px-3 py-1 text-xs font-medium transition-colors',
                                            verdict === item.value
                                                ? 'border-ink bg-panel-subtle text-ink'
                                                : 'border-line bg-canvas text-ink-faint hover:border-line-strong hover:text-ink',
                                        )}
                                    >
                                        {item.label}
                                    </button>
                                ))}
                            </div>
                        </div>

                        {index.briefs.length === 0 ? (
                            <EmptyStatePanel
                                title="当前筛选下没有报告"
                                detail="尝试切换时段或核对状态筛选条件。"
                                action={(
                                    <Button
                                        variant="secondary"
                                        onClick={() => {
                                            setSession('all')
                                            setVerdict('all')
                                        }}
                                    >
                                        重置筛选
                                    </Button>
                                )}
                            />
                        ) : (
                            <div className="space-y-3">
                                {index.briefs.map((item) => {
                                    const revisionBadge = formatRevisionBadge(item.revision)
                                    return (
                                        <Link
                                            key={item.id}
                                            href={`/research/${item.id}`}
                                            className="block rounded-lg border border-line bg-panel p-4 transition-colors hover:border-line-strong"
                                        >
                                            <div className="flex flex-wrap items-center justify-between gap-2">
                                                <div className="flex flex-wrap items-center gap-2 text-xs text-ink-faint">
                                                    <span className="tn-nums font-semibold text-ink">{item.date}</span>
                                                    <span>{item.label}</span>
                                                    {revisionBadge && <StatusPill tone="neutral">{revisionBadge}</StatusPill>}
                                                    <span className="tn-nums">{formatCoverageLabel(item.coverage_date)}</span>
                                                </div>
                                                <div className="flex items-center gap-1.5">
                                                    {item.call ? (
                                                        <>
                                                            <StatusPill tone="neutral">{`置信度 ${item.call.confidence_label}`}</StatusPill>
                                                            <StatusPill tone={verdictToTone(item.call.verdict)}>
                                                                {item.call.verdict_label}
                                                            </StatusPill>
                                                        </>
                                                    ) : (
                                                        <StatusPill tone="neutral">仅阅读</StatusPill>
                                                    )}
                                                </div>
                                            </div>

                                            <h2 className="mt-2 text-base font-semibold text-ink">
                                                {item.title}
                                            </h2>
                                            <p className="mt-1.5 text-sm leading-6 text-ink-muted">
                                                {item.call ? item.call.claim : item.summary}
                                            </p>
                                        </Link>
                                    )
                                })}
                            </div>
                        )}
                    </>
                )}

                <footer className="border-t border-line pt-4 text-xs text-ink-faint">
                    研究由 Finhub 生产与归档，仅供个人复盘参考，不构成投资建议。
                </footer>
            </div>
        </PageFrame>
    )
}
