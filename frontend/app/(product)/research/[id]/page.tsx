'use client'

import Link from 'next/link'
import { useParams } from 'next/navigation'
import { ArrowLeft, ArrowRight, ExternalLink, RefreshCcw } from 'lucide-react'

import { useAuth } from '@/contexts/AuthContext'
import { useResearchBrief } from '@/hooks/useResearchFeed'
import {
    formatCoverageLabel,
    formatPublishedMeta,
    formatRevisionBadge,
    hasMeaningfulReview,
    verdictToTone,
} from '@/lib/adapters/research'
import { BriefExecutionCheckSection } from '@/components/research/BriefExecutionCheckSection'
import { ResearchMarkdown } from '@/components/research/ResearchMarkdown'
import { Button } from '@/components/ui/Button'
import { EmptyStatePanel } from '@/components/ui/EmptyStatePanel'
import { PageFrame } from '@/components/ui/PageFrame'
import { LoadingState } from '@/components/ui/Spinner'
import { StatusPill } from '@/components/ui/StatusPill'
import { Surface } from '@/components/ui/Surface'

export default function ResearchBriefDetailPage() {
    const params = useParams<{ id?: string }>()
    const briefId = typeof params?.id === 'string' ? params.id : null
    const { token } = useAuth()
    const { brief, isLoading, isRefreshing, error, refresh } = useResearchBrief(briefId, token)

    if (isLoading) {
        return <LoadingState label="正在加载研究报告…" />
    }

    if (error || !brief) {
        return (
            <PageFrame>
                <EmptyStatePanel
                    title="未找到或暂时无法加载该报告"
                    detail={error ?? '报告可能尚未同步或编号无效。'}
                    action={(
                        <div className="flex flex-wrap items-center justify-center gap-2">
                            <Button asChild variant="secondary">
                                <Link href="/research">返回研究归档</Link>
                            </Button>
                            <Button variant="secondary" onClick={() => refresh()}>重试</Button>
                        </div>
                    )}
                />
            </PageFrame>
        )
    }

    const revisionBadge = formatRevisionBadge(brief.revision)
    const call = brief.call

    return (
        <PageFrame>
            <article className="mx-auto max-w-4xl space-y-6">
                <div className="flex flex-wrap items-center justify-between gap-3">
                    <div className="flex flex-wrap items-center gap-3 text-xs font-medium text-ink-muted">
                        <Link href="/research" className="inline-flex items-center gap-1.5 transition-colors hover:text-ink">
                            <ArrowLeft className="h-3.5 w-3.5" />
                            全部研究
                        </Link>
                        <span className="text-line-strong">/</span>
                        <Link href="/timeline" className="transition-colors hover:text-ink">
                            时间线
                        </Link>
                    </div>

                    <div className="flex items-center gap-2">
                        <Button
                            size="sm"
                            variant="secondary"
                            onClick={() => refresh()}
                            disabled={isRefreshing}
                        >
                            <RefreshCcw className="h-3.5 w-3.5" />
                            {isRefreshing ? '刷新中' : '刷新'}
                        </Button>
                        <Button asChild size="sm" variant="secondary">
                            <a href={brief.archive_url} target="_blank" rel="noreferrer">
                                Finhub 原站
                                <ExternalLink className="h-3.5 w-3.5" />
                            </a>
                        </Button>
                    </div>
                </div>

                <Surface className="space-y-4 p-5 sm:p-6">
                    <div className="flex flex-wrap items-center gap-2 text-xs text-ink-faint">
                        <span className="tn-nums font-semibold text-ink">{brief.date}</span>
                        <span>{brief.label}</span>
                        {revisionBadge && <StatusPill tone="neutral">{revisionBadge}</StatusPill>}
                        <span className="tn-nums">{formatCoverageLabel(brief.coverage_date)}</span>
                        {brief.stale && <StatusPill tone="warning">使用上次缓存</StatusPill>}
                    </div>

                    <h1 className="tn-display text-2xl font-semibold leading-tight tracking-tight text-ink sm:text-3xl">
                        {brief.title}
                    </h1>

                    <div className="flex flex-wrap items-center gap-x-4 gap-y-1 text-xs text-ink-faint">
                        <span className="tn-nums">发布时间：{formatPublishedMeta(brief.published_at)}</span>
                        <span className="font-mono">源文件：{brief.source_path}</span>
                    </div>

                    {call ? (
                        <div className="space-y-3 border-t border-line pt-4">
                            <div className="flex flex-wrap items-center gap-2">
                                <StatusPill tone={verdictToTone(call.verdict)}>{call.verdict_label}</StatusPill>
                                <StatusPill tone="neutral">{`置信度 ${call.confidence_label}`}</StatusPill>
                                {call.reviewed_at && (
                                    <span className="tn-nums text-xs text-ink-faint">
                                        核对日期：{call.reviewed_at}
                                    </span>
                                )}
                            </div>

                            <div>
                                <p className="text-[11px] font-semibold uppercase tracking-wider text-ink-faint">
                                    当时判断（冻结原文）
                                </p>
                                <p className="mt-1 text-base font-medium leading-7 text-ink">
                                    {call.claim}
                                </p>
                            </div>

                            {call.basis && (
                                <div className="rounded-md border border-line bg-canvas/50 p-3">
                                    <p className="text-[11px] font-semibold uppercase tracking-wider text-ink-faint">
                                        事前依据
                                    </p>
                                    <p className="mt-1 text-xs leading-6 text-ink-soft">{call.basis}</p>
                                </div>
                            )}

                            {call.falsifier && (
                                <div className="rounded-md border border-line bg-panel-subtle/70 p-3">
                                    <p className="text-[11px] font-semibold uppercase tracking-wider text-ink-faint">
                                        证伪条件
                                    </p>
                                    <p className="mt-1 text-xs leading-6 text-ink-soft">{call.falsifier}</p>
                                </div>
                            )}

                            {hasMeaningfulReview(call) && (
                                <div className="rounded-md border border-line-strong bg-panel-subtle p-3">
                                    <p className="text-[11px] font-semibold uppercase tracking-wider text-ink-faint">
                                        Finhub 事后核对说明{call.reviewed_at ? ` · ${call.reviewed_at}` : ''}
                                    </p>
                                    <p className="mt-1 text-xs leading-6 text-ink">{call.review}</p>
                                </div>
                            )}
                        </div>
                    ) : (
                        <div className="border-t border-line pt-3">
                            <StatusPill tone="neutral">历史旧文 · 仅阅读（无结构化判断）</StatusPill>
                        </div>
                    )}
                </Surface>

                <Surface className="p-5 sm:p-6">
                    <ResearchMarkdown content={brief.content_markdown} hideTopHeading />
                </Surface>

                <BriefExecutionCheckSection brief={brief} />

                {(brief.prev || brief.next) && (
                    <nav
                        aria-label="相邻报告"
                        className="grid gap-3 sm:grid-cols-2"
                    >
                        {brief.prev ? (
                            <Link
                                href={`/research/${brief.prev.id}`}
                                className="rounded-lg border border-line bg-panel p-4 transition-colors hover:border-line-strong"
                            >
                                <p className="flex items-center gap-1 text-xs text-ink-faint">
                                    <ArrowLeft className="h-3.5 w-3.5" />
                                    <span className="tn-nums">更新 · {brief.prev.date} {brief.prev.label}</span>
                                </p>
                                <p className="mt-1.5 line-clamp-2 text-sm font-medium text-ink">
                                    {brief.prev.claim ?? brief.prev.title}
                                </p>
                            </Link>
                        ) : <div />}

                        {brief.next && (
                            <Link
                                href={`/research/${brief.next.id}`}
                                className="rounded-lg border border-line bg-panel p-4 text-right transition-colors hover:border-line-strong"
                            >
                                <p className="flex items-center justify-end gap-1 text-xs text-ink-faint">
                                    <span className="tn-nums">更早 · {brief.next.date} {brief.next.label}</span>
                                    <ArrowRight className="h-3.5 w-3.5" />
                                </p>
                                <p className="mt-1.5 line-clamp-2 text-sm font-medium text-ink">
                                    {brief.next.claim ?? brief.next.title}
                                </p>
                            </Link>
                        )}
                    </nav>
                )}

                <footer className="border-t border-line pt-4 text-xs text-ink-faint">
                    原文归档于 <span className="font-mono">{brief.source_path}</span>，内容不再改动。个人复盘记录，不构成投资建议。
                </footer>
            </article>
        </PageFrame>
    )
}
