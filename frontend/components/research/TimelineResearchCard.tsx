'use client'

import Link from 'next/link'
import { ArrowRight, BookOpen, ExternalLink, RefreshCcw } from 'lucide-react'

import { useAuth } from '@/contexts/AuthContext'
import { useResearchIndex } from '@/hooks/useResearchFeed'
import {
    formatCoverageLabel,
    formatRevisionBadge,
    hasMeaningfulReview,
    verdictToTone,
} from '@/lib/adapters/research'
import { Button } from '@/components/ui/Button'
import { StatusPill } from '@/components/ui/StatusPill'
import { Surface } from '@/components/ui/Surface'

export function TimelineResearchCard() {
    const { token } = useAuth()
    const { index, isLoading, isRefreshing, error, refresh } = useResearchIndex(token, { limit: 1 })

    if (isLoading) {
        return (
            <Surface className="p-4">
                <div className="flex items-center justify-between gap-3">
                    <div className="flex items-center gap-2 text-xs font-medium text-ink-faint">
                        <BookOpen className="h-4 w-4" />
                        <span>正在读取最新研究…</span>
                    </div>
                    <Link
                        href="/research"
                        className="text-xs font-medium text-ink-muted transition-colors hover:text-ink"
                    >
                        研究归档
                    </Link>
                </div>
            </Surface>
        )
    }

    const archiveBaseUrl = index?.archiveBaseUrl ?? 'https://finhub.101465.xyz'
    const latest = index?.latest ?? null

    if (error || !index || !latest) {
        const message = error
            ?? index?.errorMessage
            ?? '当前暂无可展示的研究报告。'
        return (
            <Surface className="p-4">
                <div className="flex flex-col gap-3 sm:flex-row sm:items-center sm:justify-between">
                    <div className="min-w-0">
                        <div className="flex items-center gap-2">
                            <span className="inline-flex items-center gap-1.5 text-xs font-semibold text-ink">
                                <BookOpen className="h-3.5 w-3.5 text-ink-faint" />
                                Finhub 研究
                            </span>
                            <StatusPill tone="neutral">
                                {index?.status === 'UNCONFIGURED' ? '未连接' : '暂不可用'}
                            </StatusPill>
                        </div>
                        <p className="mt-1.5 text-xs leading-5 text-ink-muted">{message}</p>
                    </div>
                    <div className="flex shrink-0 flex-wrap items-center gap-2">
                        <Button
                            size="sm"
                            variant="secondary"
                            onClick={() => refresh()}
                            disabled={isRefreshing}
                        >
                            <RefreshCcw className="h-3.5 w-3.5" />
                            重试
                        </Button>
                        <Button asChild size="sm" variant="secondary">
                            <a href={archiveBaseUrl} target="_blank" rel="noreferrer">
                                原站归档
                                <ExternalLink className="h-3.5 w-3.5" />
                            </a>
                        </Button>
                    </div>
                </div>
            </Surface>
        )
    }

    const revisionBadge = formatRevisionBadge(latest.revision)
    const call = latest.call

    return (
        <Surface className="p-4 sm:p-5">
            <div className="flex flex-col gap-3 sm:flex-row sm:items-start sm:justify-between">
                <div className="flex flex-wrap items-center gap-2 text-xs text-ink-faint">
                    <span className="inline-flex items-center gap-1.5 rounded-full bg-panel-subtle px-2.5 py-1 font-semibold text-ink">
                        <BookOpen className="h-3.5 w-3.5" />
                        最新研究
                    </span>
                    <span className="tn-nums font-medium text-ink">{latest.date}</span>
                    <span>{latest.label}</span>
                    {revisionBadge && <StatusPill tone="neutral">{revisionBadge}</StatusPill>}
                    <span className="tn-nums">{formatCoverageLabel(latest.coverage_date)}</span>
                    {index.stale && (
                        <StatusPill tone="warning">
                            {index.syncedLabel ? `缓存截至 ${index.syncedLabel}` : '使用上次缓存'}
                        </StatusPill>
                    )}
                </div>

                <div className="flex shrink-0 items-center gap-2">
                    <Button
                        size="sm"
                        variant="ghost"
                        onClick={() => refresh()}
                        disabled={isRefreshing}
                        aria-label="刷新研究索引"
                    >
                        <RefreshCcw className="h-3.5 w-3.5" />
                        <span className="hidden sm:inline">{isRefreshing ? '刷新中' : '刷新'}</span>
                    </Button>
                    <Link
                        href="/research"
                        className="inline-flex items-center gap-1 rounded-md px-2 py-1 text-xs font-medium text-ink-muted transition-colors hover:bg-panel-subtle hover:text-ink"
                    >
                        全部研究
                        {index.counts ? ` (${index.counts.total})` : ''}
                    </Link>
                </div>
            </div>

            <div className="mt-3 space-y-2.5">
                <div className="flex flex-wrap items-center gap-2">
                    <h2 className="text-base font-semibold leading-snug text-ink">
                        <Link href={`/research/${latest.id}`} className="transition-colors hover:underline">
                            {latest.title}
                        </Link>
                    </h2>
                    {call ? (
                        <>
                            <StatusPill tone={verdictToTone(call.verdict)}>{call.verdict_label}</StatusPill>
                            <StatusPill tone="neutral">{`置信度 ${call.confidence_label}`}</StatusPill>
                        </>
                    ) : (
                        <StatusPill tone="neutral">仅阅读</StatusPill>
                    )}
                </div>

                <p className="text-sm leading-6 text-ink-soft">
                    {call ? call.claim : latest.summary}
                </p>

                {call?.falsifier && (
                    <div className="rounded-md border border-line bg-panel-subtle/60 px-3 py-2 text-xs leading-5 text-ink-muted">
                        <span className="font-semibold text-ink">证伪条件：</span>
                        {call.falsifier}
                    </div>
                )}

                {hasMeaningfulReview(call) && call && (
                    <div className="rounded-md border border-line bg-canvas/50 px-3 py-2 text-xs leading-5 text-ink-muted">
                        <span className="font-semibold text-ink">
                            Finhub 核对{call.reviewed_at ? `（${call.reviewed_at}）` : ''}：
                        </span>
                        {call.review}
                    </div>
                )}

                {index.stale && index.errorMessage && (
                    <p className="text-xs text-warning">{index.errorMessage}</p>
                )}
            </div>

            <div className="mt-4 flex flex-wrap items-center justify-between gap-3 border-t border-line pt-3">
                <div className="flex flex-wrap items-center gap-3 text-xs text-ink-faint">
                    {index.counts && (
                        <span className="tn-nums">
                            含判断 {index.counts.withCall} 份 · 待核对 {index.counts.pendingReview} 份
                        </span>
                    )}
                    {index.syncedLabel && !index.stale && (
                        <span className="tn-nums">同步于 {index.syncedLabel}</span>
                    )}
                </div>

                <div className="flex flex-wrap items-center gap-2">
                    <Button asChild size="sm">
                        <Link href={`/research/${latest.id}`}>
                            读全文
                            <ArrowRight className="h-3.5 w-3.5" />
                        </Link>
                    </Button>
                    <Button asChild size="sm" variant="secondary">
                        <Link href={`/research/${latest.id}#execution-check`}>
                            盘后核对
                        </Link>
                    </Button>
                    <Button asChild size="sm" variant="secondary">
                        <a href={latest.archive_url} target="_blank" rel="noreferrer">
                            原站
                            <ExternalLink className="h-3.5 w-3.5" />
                        </a>
                    </Button>
                </div>
            </div>
        </Surface>
    )
}
