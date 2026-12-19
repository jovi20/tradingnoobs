'use client'

import Link from 'next/link'

import {
    Drawer,
    DrawerBody,
    DrawerContent,
    DrawerDescription,
    DrawerHeader,
    DrawerTitle,
} from '@/components/ui/Drawer'
import { StatusPill } from '@/components/ui/StatusPill'
import type { ImpulseVersionOut, WeeklyCheckVersionOut } from '@/lib/api/decisions'
import {
    formatDecisionDateTime,
    formatDecimalString,
    getChangeKindLabel,
    getIntendedActionLabel,
    getJudgementLabel,
    getLinkInactiveReasonLabel,
    getMarketLabel,
    getTradeEventTypeLabel,
    getTriggerTypeLabel,
} from '@/lib/adapters/decisions'

interface VersionHistoryProps {
    open: boolean
    onOpenChange: (open: boolean) => void
    versions: ImpulseVersionOut[]
    timeZone: string
    symbol: string
}

export function VersionHistory({
    open,
    onOpenChange,
    versions,
    timeZone,
    symbol,
}: VersionHistoryProps) {
    const ordered = [...versions].sort((a, b) => b.version_no - a.version_no)

    return (
        <Drawer open={open} onOpenChange={onOpenChange}>
            <DrawerContent side="right">
                <DrawerHeader>
                    <DrawerTitle>版本历史 · <span className="font-mono">{symbol}</span></DrawerTitle>
                    <DrawerDescription>
                        所有修订、复核与撤回均以只追加快照保存，共 <span className="tn-nums">{ordered.length}</span> 版。
                    </DrawerDescription>
                </DrawerHeader>
                <DrawerBody className="space-y-3">
                    {ordered.map((version, index) => (
                        <article
                            key={version.public_id}
                            className="space-y-2 rounded-md border border-line bg-canvas p-3.5 text-xs"
                        >
                            <div className="flex flex-wrap items-center justify-between gap-2">
                                <div className="flex flex-wrap items-center gap-1.5">
                                    <span className="tn-nums font-mono font-semibold text-ink">
                                        第 {version.version_no} 版
                                    </span>
                                    <StatusPill tone={index === 0 ? 'review' : 'neutral'}>
                                        {getChangeKindLabel(version.change_kind)}
                                    </StatusPill>
                                    {index === 0 && <StatusPill tone="neutral">当前</StatusPill>}
                                </div>
                                <span className="tn-nums text-[11px] text-ink-faint">
                                    {formatDecisionDateTime(version.recorded_at, timeZone)}
                                </span>
                            </div>

                            {version.reason && (
                                <p className="break-words rounded bg-panel-subtle px-2.5 py-1.5 text-ink-soft">
                                    原因：{version.reason}
                                </p>
                            )}

                            <dl className="grid grid-cols-2 gap-x-3 gap-y-1 text-ink-muted">
                                <div>
                                    <dt className="text-[10px] text-ink-faint">标的 / 市场</dt>
                                    <dd className="font-mono text-ink">
                                        {version.symbol} · {getMarketLabel(version.market)}
                                    </dd>
                                </div>
                                <div>
                                    <dt className="text-[10px] text-ink-faint">想做什么 / 触发</dt>
                                    <dd className="text-ink">
                                        {getIntendedActionLabel(version.intended_action)} · {getTriggerTypeLabel(version.trigger_type)}
                                    </dd>
                                </div>
                                <div>
                                    <dt className="text-[10px] text-ink-faint">冷静期截止</dt>
                                    <dd className="tn-nums text-ink-soft">
                                        {formatDecisionDateTime(version.cooldown_until, timeZone)}
                                    </dd>
                                </div>
                                <div>
                                    <dt className="text-[10px] text-ink-faint">状态 / 自我判断</dt>
                                    <dd className="text-ink-soft">
                                        {version.status} · {getJudgementLabel(version.judgement)}
                                    </dd>
                                </div>
                            </dl>

                            {version.seen_price && (
                                <p className="tn-nums text-ink-muted">
                                    看到的价格：
                                    <span className="font-mono text-ink">
                                        {formatDecimalString(version.seen_price.price)} {version.seen_price.currency}
                                    </span>
                                    {' '}（{version.seen_price.source}）
                                </p>
                            )}

                            {version.trigger_note && (
                                <p className="break-words text-ink-muted">触发说明：{version.trigger_note}</p>
                            )}
                            {version.intent_note && (
                                <p className="break-words text-ink-muted">意图说明：{version.intent_note}</p>
                            )}
                            {version.pending_link_note && (
                                <p className="break-words text-ink-muted">待关联说明：{version.pending_link_note}</p>
                            )}
                            {version.review_note && (
                                <p className="break-words text-ink-muted">复核备注：{version.review_note}</p>
                            )}

                            {version.links.length > 0 && (
                                <div className="space-y-1 border-t border-line pt-2">
                                    <p className="text-[10px] font-semibold text-ink-faint">
                                        该版本关联成交（<span className="tn-nums">{version.links.length}</span>）
                                    </p>
                                    {version.links.map((link) => (
                                        <div
                                            key={link.position_event_public_id}
                                            className="flex flex-wrap items-center justify-between gap-1 text-[11px]"
                                        >
                                            <Link
                                                href={`/positions/${link.trading_position_public_id}`}
                                                className="underline underline-offset-2 hover:text-ink"
                                            >
                                                {getTradeEventTypeLabel(link.event_type)} ·{' '}
                                                <span className="tn-nums">
                                                    {formatDecisionDateTime(link.event_time, timeZone)}
                                                </span>
                                            </Link>
                                            {!link.active && (
                                                <span className="text-warning">
                                                    {getLinkInactiveReasonLabel(link.inactive_reason)}
                                                </span>
                                            )}
                                        </div>
                                    ))}
                                </div>
                            )}
                        </article>
                    ))}
                </DrawerBody>
            </DrawerContent>
        </Drawer>
    )
}

interface WeeklyVersionHistoryDrawerProps {
    open: boolean
    onOpenChange: (open: boolean) => void
    weekLabel: string
    versions: WeeklyCheckVersionOut[]
    timeZone: string
}

export function WeeklyVersionHistoryDrawer({
    open,
    onOpenChange,
    weekLabel,
    versions,
    timeZone,
}: WeeklyVersionHistoryDrawerProps) {
    const ordered = [...versions].sort((a, b) => b.version_no - a.version_no)

    return (
        <Drawer open={open} onOpenChange={onOpenChange}>
            <DrawerContent side="right">
                <DrawerHeader>
                    <DrawerTitle>周检版本历史</DrawerTitle>
                    <DrawerDescription>{weekLabel}</DrawerDescription>
                </DrawerHeader>
                <DrawerBody className="space-y-3">
                    {ordered.map((version, index) => (
                        <article
                            key={version.public_id}
                            className="space-y-2 rounded-md border border-line bg-canvas p-3.5 text-xs"
                        >
                            <div className="flex flex-wrap items-center justify-between gap-2">
                                <div className="flex items-center gap-1.5">
                                    <span className="tn-nums font-mono font-semibold text-ink">
                                        第 {version.version_no} 版
                                    </span>
                                    <StatusPill tone={index === 0 ? 'review' : 'neutral'}>
                                        {getChangeKindLabel(version.change_kind)}
                                    </StatusPill>
                                </div>
                                <span className="tn-nums text-[11px] text-ink-faint">
                                    {formatDecisionDateTime(version.recorded_at, timeZone)}
                                </span>
                            </div>

                            {version.reason && (
                                <p className="break-words rounded bg-panel-subtle px-2.5 py-1.5 text-ink-soft">
                                    原因：{version.reason}
                                </p>
                            )}

                            <p className="text-ink-muted">
                                状态：{version.status === 'COMPLETED' ? '已完成' : '已撤回'} ·{' '}
                                {version.completion_mode === 'QUICK_NO_CHANGE' ? '零成交一键完成' : '完整周检'}
                            </p>
                            {version.went_well && (
                                <p className="break-words text-ink-soft">做对的一件事：{version.went_well}</p>
                            )}
                            {version.recurring_issue && (
                                <p className="break-words text-ink-soft">重复出现的问题：{version.recurring_issue}</p>
                            )}
                            {version.improvement_public_id && (
                                <p className="break-words text-ink-muted">
                                    当时活跃改进项 ID：<span className="font-mono">{version.improvement_public_id}</span>
                                </p>
                            )}
                        </article>
                    ))}
                </DrawerBody>
            </DrawerContent>
        </Drawer>
    )
}
