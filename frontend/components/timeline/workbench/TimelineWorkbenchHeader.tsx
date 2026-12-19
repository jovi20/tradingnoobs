import Link from 'next/link'
import { Clock3, Plus, RefreshCcw, Timer } from 'lucide-react'

import { formatTrustLabel } from '@/lib/adapters/timeline'
import { StatusPill } from '@/components/ui/StatusPill'
import { Button } from '@/components/ui/Button'
import type { TrustMeta } from '@/lib/read-models'

interface TimelineWorkbenchHeaderProps {
    pageMeta: TrustMeta
    onRefresh: () => void
}

export function TimelineWorkbenchHeader({ pageMeta, onRefresh }: TimelineWorkbenchHeaderProps) {
    const trustLabel = formatTrustLabel(pageMeta)

    return (
        <header className="flex flex-col gap-4 md:flex-row md:items-end md:justify-between">
            <div className="max-w-3xl">
                <div className="inline-flex items-center gap-2 rounded-full bg-ink px-3 py-1.5 text-xs font-semibold text-canvas">
                    <Clock3 className="h-3.5 w-3.5" />
                    交易日志
                </div>
                <h1 className="tn-display mt-4 text-3xl font-semibold tracking-tight text-ink md:text-[2.5rem] md:leading-tight">
                    记录交易，回看决定
                </h1>
                <p className="mt-2 text-sm leading-6 text-ink-muted md:text-base">
                    记下这次操作和理由，再从最近的交易开始复盘。
                </p>
                <div className="mt-3 flex flex-wrap items-center gap-2 text-xs text-ink-faint">
                    <span className="tn-nums">数据截至 {new Date(pageMeta.as_of).toLocaleString('zh-CN')}</span>
                    {trustLabel && <StatusPill>{trustLabel}</StatusPill>}
                </div>
            </div>

            <div className="flex shrink-0 flex-wrap items-center gap-2 self-start md:self-auto">
                <Button asChild>
                    <Link href="/positions/new"><Plus className="h-4 w-4" />记一笔</Link>
                </Button>
                <Button asChild variant="secondary">
                    <Link href="/decisions/new"><Timer className="h-4 w-4" />记冲动</Link>
                </Button>
                <Button variant="secondary" onClick={onRefresh}>
                    <RefreshCcw className="h-4 w-4" />
                    刷新
                </Button>
            </div>
        </header>
    )
}
