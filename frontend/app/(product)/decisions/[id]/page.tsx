'use client'

import Link from 'next/link'
import { useParams } from 'next/navigation'
import { useRef, useState, type FormEvent } from 'react'
import { useQuery, useQueryClient } from '@tanstack/react-query'
import { ArrowLeft, History, Pencil, Plus, RefreshCcw } from 'lucide-react'

import { useAuth } from '@/contexts/AuthContext'
import { ImpulseMirror } from '@/components/decisions/ImpulseMirror'
import { ImpulseReviewDialog } from '@/components/decisions/ImpulseReviewDialog'
import { ImpulseRevisionDialog } from '@/components/decisions/ImpulseRevisionDialog'
import { ImpulseWithdrawDialog } from '@/components/decisions/ImpulseWithdrawDialog'
import { ManualPriceForm } from '@/components/decisions/ManualPriceForm'
import { PriceEvidencePanel } from '@/components/decisions/PriceEvidencePanel'
import { VersionHistory } from '@/components/decisions/VersionHistory'
import { Button } from '@/components/ui/Button'
import { Callout } from '@/components/ui/Callout'
import { EmptyStatePanel } from '@/components/ui/EmptyStatePanel'
import { Input } from '@/components/ui/Input'
import { PageFrame } from '@/components/ui/PageFrame'
import { LoadingState } from '@/components/ui/Spinner'
import { StatusPill } from '@/components/ui/StatusPill'
import { decisionsAPI, type ImpulseDetail, type ManualPriceOut } from '@/lib/api/decisions'
import {
    CONTRARIAN_PROMPT_QUESTION,
    formatCooldownRemaining,
    formatDecisionApiError,
    formatDecisionDateTime,
    formatDecimalString,
    formatManualPriceSummary,
    getContrarianAnswerLabel,
    getDisplayStateMeta,
    getIntendedActionLabel,
    getJudgementLabel,
    getLinkInactiveReasonLabel,
    getMarketLabel,
    getTradeEventTypeLabel,
    getTriggerTypeLabel,
} from '@/lib/adapters/decisions'

function ManualPriceWithdrawInline({
    row,
    token,
    onDone,
    onCancel,
}: {
    row: ManualPriceOut
    token: string
    onDone: () => void
    onCancel: () => void
}) {
    // Spec §7.1: 撤回原因必填，无默认文案；Spec §3.3: 只提交 { reason }
    const [reason, setReason] = useState('')
    const [error, setError] = useState('')
    const [busy, setBusy] = useState(false)
    const retryRef = useRef<{ payload: string; key: string } | null>(null)

    async function handleSubmit(event: FormEvent) {
        event.preventDefault()
        if (busy) return
        setError('')
        const trimmedReason = reason.trim()
        if (!trimmedReason) {
            setError('撤回手动价格记录必须填写原因。')
            return
        }
        const payload = { reason: trimmedReason }
        const serialized = JSON.stringify(payload)
        if (retryRef.current?.payload !== serialized) {
            retryRef.current = { payload: serialized, key: crypto.randomUUID() }
        }
        setBusy(true)
        try {
            await decisionsAPI.withdrawManualPrice(row.public_id, payload, retryRef.current.key, token)
            retryRef.current = null
            onDone()
        } catch (err) {
            setError(formatDecisionApiError(err, '撤回手动价格失败，请重试。'))
        } finally {
            setBusy(false)
        }
    }

    return (
        <form onSubmit={handleSubmit} className="mt-2 space-y-2 rounded-md border border-line-strong bg-panel p-3" noValidate>
            <label htmlFor={`mp-withdraw-${row.public_id}`} className="block text-xs font-semibold text-ink-soft">
                撤回原因 <span className="text-loss">*</span>
            </label>
            <Input
                id={`mp-withdraw-${row.public_id}`}
                required
                maxLength={300}
                value={reason}
                onChange={(e) => setReason(e.target.value)}
                placeholder="请写明撤回这条手动记录的原因"
            />
            {error && <div role="alert"><Callout kind="error">{error}</Callout></div>}
            <div className="flex flex-wrap gap-2">
                <Button type="submit" size="sm" variant="danger" loading={busy}>确认撤回</Button>
                <Button type="button" size="sm" variant="ghost" disabled={busy} onClick={onCancel}>取消</Button>
            </div>
        </form>
    )
}

export default function DecisionDetailPage() {
    const params = useParams<{ id?: string }>()
    const impulseId = typeof params?.id === 'string' ? params.id : null
    const { token, user } = useAuth()
    const queryClient = useQueryClient()
    const timeZone = user?.timezone || 'UTC'

    const [historyOpen, setHistoryOpen] = useState(false)
    const [reviewOpen, setReviewOpen] = useState(false)
    const [reviseOpen, setReviseOpen] = useState(false)
    const [withdrawOpen, setWithdrawOpen] = useState(false)

    const [manualFormState, setManualFormState] = useState<{ open: boolean; original?: ManualPriceOut | null }>({
        open: false,
        original: null,
    })
    const [withdrawingManualId, setWithdrawingManualId] = useState<string | null>(null)
    const [showAllManualChain, setShowAllManualChain] = useState(false)
    const [notice, setNotice] = useState('')

    const query = useQuery({
        queryKey: ['decision-impulse', token, impulseId],
        queryFn: () => decisionsAPI.getImpulse(impulseId!, token!),
        enabled: !!token && !!impulseId,
    })

    const refreshDetail = (updated?: ImpulseDetail, message?: string) => {
        if (message) setNotice(message)
        if (updated && impulseId) {
            queryClient.setQueryData(['decision-impulse', token, impulseId], updated)
        } else {
            void queryClient.invalidateQueries({ queryKey: ['decision-impulse', token, impulseId] })
        }
        void queryClient.invalidateQueries({ queryKey: ['decisions-impulses'] })
        void queryClient.invalidateQueries({ queryKey: ['decisions-impulses-open'] })
        void queryClient.invalidateQueries({ queryKey: ['decisions-weekly-current'] })
        void queryClient.invalidateQueries({ queryKey: ['decision-mirror'] })
    }

    if (!impulseId) {
        return (
            <PageFrame density="normal">
                <EmptyStatePanel
                    title="无效的冲动编号"
                    action={<Button asChild variant="secondary"><Link href="/decisions">返回决策首页</Link></Button>}
                />
            </PageFrame>
        )
    }

    if (query.isPending) {
        return (
            <PageFrame density="normal">
                <LoadingState label="正在读取冲动详情…" />
            </PageFrame>
        )
    }

    if (query.error || !query.data) {
        return (
            <PageFrame density="normal">
                <EmptyStatePanel
                    title="未找到或暂时无法加载这条冲动记录"
                    detail={query.error ? formatDecisionApiError(query.error) : '该记录可能不存在。'}
                    action={(
                        <div className="flex flex-wrap justify-center gap-2">
                            <Button asChild variant="secondary">
                                <Link href="/decisions">返回决策首页</Link>
                            </Button>
                            <Button variant="secondary" onClick={() => query.refetch()}>重试</Button>
                        </div>
                    )}
                />
            </PageFrame>
        )
    }

    const impulse = query.data
    const cur = impulse.current
    const stateMeta = getDisplayStateMeta(impulse.display_state)
    const isWithdrawn = cur.status === 'WITHDRAWN'

    const reviewButtonLabel = cur.status === 'OPEN'
        ? '复核结果'
        : cur.status === 'EXECUTED_PENDING_LINK'
            ? '补关联 / 改判'
            : cur.status === 'ARCHIVED_UNREVIEWED'
                ? '迟到复核'
                : '修改复核结果'

    const manualPrices = impulse.manual_prices ?? []
    const activeManualPrices = manualPrices.filter((row) => !row.superseded_by && !row.withdrawn)
    const displayedManualPrices = showAllManualChain ? manualPrices : activeManualPrices

    return (
        <PageFrame density="normal">
            <div className="space-y-6">
                {/* Top navigation row */}
                <div className="flex flex-wrap items-center justify-between gap-3">
                    <Link
                        href="/decisions"
                        className="inline-flex items-center gap-1.5 text-xs font-medium text-ink-muted transition-colors hover:text-ink"
                    >
                        <ArrowLeft className="h-3.5 w-3.5" />
                        返回决策首页
                    </Link>

                    <div className="flex flex-wrap items-center gap-2">
                        <Button
                            type="button"
                            size="sm"
                            variant="outline"
                            onClick={() => setHistoryOpen(true)}
                        >
                            <History className="h-3.5 w-3.5" />
                            版本历史（第 <span className="tn-nums">{cur.version_no}</span> 版）
                        </Button>
                        <Button
                            type="button"
                            size="sm"
                            variant="outline"
                            onClick={() => query.refetch()}
                            disabled={query.isFetching}
                        >
                            <RefreshCcw className="h-3.5 w-3.5" />
                            刷新
                        </Button>
                    </div>
                </div>

                {notice && (
                    <p role="status" className="rounded-md border border-line bg-panel-subtle px-4 py-2.5 text-xs text-ink">
                        {notice}
                    </p>
                )}

                {/* Impulse core card */}
                <section className="space-y-4 rounded-lg border border-line bg-panel p-5 shadow-panel dark:shadow-none">
                    <div className="flex flex-wrap items-start justify-between gap-3">
                        <div className="min-w-0 space-y-1">
                            <div className="flex flex-wrap items-center gap-2">
                                <h1 className="font-mono text-2xl font-semibold tracking-tight text-ink">
                                    {cur.symbol}
                                </h1>
                                <StatusPill tone="neutral">{getMarketLabel(cur.market)}</StatusPill>
                                <StatusPill tone={stateMeta.tone}>{stateMeta.label}</StatusPill>
                                {impulse.entry_mode === 'BACKFILL' && (
                                    <StatusPill tone="warning">补记</StatusPill>
                                )}
                                {impulse.is_late_reviewed && (
                                    <StatusPill tone="neutral">迟到复核</StatusPill>
                                )}
                            </div>
                            <p className="text-sm text-ink-soft">
                                想做：{getIntendedActionLabel(cur.intended_action)} · 触发：{getTriggerTypeLabel(cur.trigger_type)}
                            </p>
                        </div>

                        {!isWithdrawn && (
                            <div className="flex flex-wrap gap-2">
                                <Button size="sm" onClick={() => setReviewOpen(true)}>
                                    {reviewButtonLabel}
                                </Button>
                                <Button size="sm" variant="secondary" onClick={() => setReviseOpen(true)}>
                                    <Pencil className="h-3.5 w-3.5" />
                                    修订内容
                                </Button>
                                <Button size="sm" variant="ghost" onClick={() => setWithdrawOpen(true)}>
                                    撤回
                                </Button>
                            </div>
                        )}
                    </div>

                    {isWithdrawn && (
                        <Callout kind="info" title="该冲动记录已撤回">
                            撤回原因：{cur.reason || '（无）'}。历史版本完整保留，不可再复核或修订。
                        </Callout>
                    )}

                    {/* Contrarian answer */}
                    <div className="rounded-md border border-line bg-canvas p-3.5 text-xs">
                        <p className="text-ink-faint">事前逆向一问（不可修订）</p>
                        <p className="mt-1 text-sm font-medium text-ink">
                            {CONTRARIAN_PROMPT_QUESTION} → {getContrarianAnswerLabel(impulse.contrarian_answer)}
                        </p>
                    </div>

                    {/* Timestamps & cooldown */}
                    <dl className="grid gap-3 text-xs sm:grid-cols-2 lg:grid-cols-3">
                        <div className="rounded-md border border-line bg-canvas p-3">
                            <dt className="text-ink-faint">发生时间</dt>
                            <dd className="tn-nums mt-1 font-medium text-ink">
                                {formatDecisionDateTime(impulse.occurred_at, timeZone)}
                            </dd>
                            {impulse.entry_mode === 'BACKFILL' && impulse.backfill_reason && (
                                <dd className="mt-1 break-words text-[11px] text-warning">
                                    补记原因：{impulse.backfill_reason}
                                </dd>
                            )}
                        </div>

                        <div className="rounded-md border border-line bg-canvas p-3">
                            <dt className="text-ink-faint">冷静期截止</dt>
                            <dd className="tn-nums mt-1 font-medium text-ink">
                                {formatDecisionDateTime(cur.cooldown_until, timeZone)}
                            </dd>
                            <dd className="tn-nums mt-1 text-[11px] text-ink-muted">
                                {impulse.display_state === 'COOLING'
                                    ? formatCooldownRemaining(cur.cooldown_until)
                                    : impulse.reviewed_before_cooldown_end === true
                                        ? '首次复核或关联成交发生在冷静期结束前'
                                        : impulse.reviewed_before_cooldown_end === false
                                            ? '冷静期结束后完成复核'
                                            : '冷静期已结束'}
                            </dd>
                        </div>

                        <div className="rounded-md border border-line bg-canvas p-3">
                            <dt className="text-ink-faint">当下看到的价格</dt>
                            {cur.seen_price ? (
                                <>
                                    <dd className="tn-nums mt-1 font-mono font-semibold text-ink">
                                        {formatDecimalString(cur.seen_price.price)} {cur.seen_price.currency}
                                    </dd>
                                    <dd className="mt-1 break-words text-[11px] text-ink-muted">
                                        来源：{cur.seen_price.source}
                                    </dd>
                                </>
                            ) : (
                                <dd className="mt-1 text-ink-muted">未填写</dd>
                            )}
                        </div>
                    </dl>

                    {(cur.trigger_note || cur.intent_note) && (
                        <div className="grid gap-3 border-t border-line pt-3 text-xs sm:grid-cols-2">
                            {cur.trigger_note && (
                                <div>
                                    <p className="font-semibold text-ink-faint">触发说明</p>
                                    <p className="mt-1 break-words leading-5 text-ink-soft">{cur.trigger_note}</p>
                                </div>
                            )}
                            {cur.intent_note && (
                                <div>
                                    <p className="font-semibold text-ink-faint">操作意图说明</p>
                                    <p className="mt-1 break-words leading-5 text-ink-soft">{cur.intent_note}</p>
                                </div>
                            )}
                        </div>
                    )}
                </section>

                {/* Review outcome & linked trades */}
                {(cur.status !== 'OPEN' || cur.links.length > 0) && (
                    <section
                        aria-label="复核与关联成交"
                        className="space-y-3 rounded-lg border border-line bg-panel p-5 shadow-panel dark:shadow-none"
                    >
                        <div className="flex flex-wrap items-center justify-between gap-2">
                            <h2 className="text-base font-semibold text-ink">复核与关联成交</h2>
                            <StatusPill tone="neutral">{`自我判断：${getJudgementLabel(cur.judgement)}`}</StatusPill>
                        </div>

                        {cur.pending_link_note && (
                            <div className="rounded-md border border-warning/30 bg-warning/8 px-3.5 py-2.5 text-xs text-ink-soft">
                                待关联说明：{cur.pending_link_note}
                            </div>
                        )}

                        {cur.review_note && (
                            <p className="break-words rounded-md bg-panel-subtle px-3.5 py-2.5 text-sm leading-6 text-ink-soft">
                                {cur.review_note}
                            </p>
                        )}

                        {cur.links.length > 0 && (
                            <div className="space-y-2">
                                <p className="text-xs font-semibold text-ink-soft">
                                    当前版本关联成交（<span className="tn-nums">{cur.links.length}</span> 笔）
                                </p>
                                {cur.links.map((link) => (
                                    <div
                                        key={link.position_event_public_id}
                                        className="flex flex-wrap items-center justify-between gap-2 rounded-md border border-line bg-canvas px-3 py-2.5 text-xs"
                                    >
                                        <div className="flex flex-wrap items-center gap-2">
                                            <Link
                                                href={`/positions/${link.trading_position_public_id}`}
                                                className="font-medium text-ink underline underline-offset-4 hover:text-ink-soft"
                                            >
                                                {getTradeEventTypeLabel(link.event_type)} ·{' '}
                                                <span className="tn-nums">{formatDecisionDateTime(link.event_time, timeZone)}</span>
                                            </Link>
                                            {link.symbol_matches === false && (
                                                <StatusPill tone="warning">标的不一致</StatusPill>
                                            )}
                                        </div>
                                        {link.active ? (
                                            <StatusPill tone="neutral">有效关联</StatusPill>
                                        ) : (
                                            <StatusPill tone="warning">
                                                {getLinkInactiveReasonLabel(link.inactive_reason)}
                                            </StatusPill>
                                        )}
                                    </div>
                                ))}
                            </div>
                        )}
                    </section>
                )}

                {/* Manual price fallback (ALWAYS available, independent of DECISION_PRICE_EVIDENCE) */}
                <section
                    aria-label="手动填价与本人确认"
                    className="space-y-4 rounded-lg border border-line bg-panel p-5 shadow-panel dark:shadow-none"
                >
                    <div className="flex flex-wrap items-start justify-between gap-3">
                        <div>
                            <h2 className="text-base font-semibold text-ink">手动填价与本人确认</h2>
                            <p className="mt-0.5 text-xs text-ink-muted">
                                核心兜底记录，不受系统价格能力开关影响；本人确认与系统判定并列保留，互不覆盖。
                            </p>
                        </div>
                        <div className="flex flex-wrap gap-2">
                            {manualPrices.length > activeManualPrices.length && (
                                <Button
                                    type="button"
                                    size="sm"
                                    variant="ghost"
                                    onClick={() => setShowAllManualChain((prev) => !prev)}
                                >
                                    {showAllManualChain ? '只看有效记录' : `显示全部修订链 (${manualPrices.length})`}
                                </Button>
                            )}
                            {!isWithdrawn && (
                                <Button
                                    type="button"
                                    size="sm"
                                    variant="secondary"
                                    onClick={() => {
                                        setWithdrawingManualId(null)
                                        setManualFormState({ open: true, original: null })
                                    }}
                                >
                                    <Plus className="h-3.5 w-3.5" />
                                    添加手动价格 / 确认
                                </Button>
                            )}
                        </div>
                    </div>

                    {manualFormState.open && token && (
                        <ManualPriceForm
                            key={manualFormState.original?.public_id ?? 'new'}
                            impulseId={impulse.public_id}
                            market={cur.market}
                            token={token}
                            timeZone={timeZone}
                            original={manualFormState.original}
                            onCancel={() => setManualFormState({ open: false, original: null })}
                            onSaved={() => {
                                setManualFormState({ open: false, original: null })
                                refreshDetail(undefined, '手动价格记录已保存。')
                            }}
                        />
                    )}

                    {displayedManualPrices.length === 0 ? (
                        <p className="text-xs text-ink-muted">
                            暂无有效手动填价或本人确认记录。可在港股/加密计价不一致或系统判定为未知时手动记录某日价格。
                        </p>
                    ) : (
                        <div className="space-y-2.5">
                            {displayedManualPrices.map((row) => {
                                const isActiveRow = !row.superseded_by && !row.withdrawn
                                return (
                                    <div
                                        key={row.public_id}
                                        className="rounded-md border border-line bg-canvas p-3.5 text-xs"
                                    >
                                        <div className="flex flex-wrap items-start justify-between gap-2">
                                            <div className="space-y-1">
                                                <div className="flex flex-wrap items-center gap-1.5">
                                                    <span className="tn-nums font-mono font-semibold text-ink">
                                                        {row.observed_date}
                                                    </span>
                                                    <StatusPill tone="neutral">
                                                        {row.kind === 'TOUCH_CONFIRMATION' ? '本人确认' : '手动价格'}
                                                    </StatusPill>
                                                    {row.withdrawn && <StatusPill tone="warning">已撤回</StatusPill>}
                                                    {row.superseded_by && <StatusPill tone="neutral">已被修订</StatusPill>}
                                                </div>
                                                <p className="tn-nums break-words text-ink-soft">
                                                    {formatManualPriceSummary(row, timeZone)}
                                                </p>
                                                {row.reason && (
                                                    <p className="break-words text-ink-faint">原因：{row.reason}</p>
                                                )}
                                            </div>

                                            {isActiveRow && !isWithdrawn && (
                                                <div className="flex flex-wrap gap-1.5">
                                                    <Button
                                                        type="button"
                                                        size="sm"
                                                        variant="ghost"
                                                        onClick={() => {
                                                            setWithdrawingManualId(null)
                                                            setManualFormState({ open: true, original: row })
                                                        }}
                                                    >
                                                        修订
                                                    </Button>
                                                    <Button
                                                        type="button"
                                                        size="sm"
                                                        variant="ghost"
                                                        onClick={() => {
                                                            setManualFormState({ open: false, original: null })
                                                            setWithdrawingManualId(
                                                                withdrawingManualId === row.public_id ? null : row.public_id,
                                                            )
                                                        }}
                                                    >
                                                        撤回
                                                    </Button>
                                                </div>
                                            )}
                                        </div>

                                        {withdrawingManualId === row.public_id && token && (
                                            <ManualPriceWithdrawInline
                                                row={row}
                                                token={token}
                                                onCancel={() => setWithdrawingManualId(null)}
                                                onDone={() => {
                                                    setWithdrawingManualId(null)
                                                    refreshDetail(undefined, '手动价格记录已撤回。')
                                                }}
                                            />
                                        )}
                                    </div>
                                )
                            })}
                        </div>
                    )}
                </section>

                {/* Capability-gated Price Evidence Panel (returns null and makes 0 requests when disabled) */}
                {token && (
                    <PriceEvidencePanel
                        impulseId={impulse.public_id}
                        currentVersionNo={cur.version_no}
                        token={token}
                        timeZone={timeZone}
                    />
                )}

                {/* Read-only mirror for this symbol */}
                {token && (
                    <ImpulseMirror
                        symbol={cur.symbol}
                        market={cur.market}
                        token={token}
                        timeZone={timeZone}
                        defaultExpanded={false}
                    />
                )}

                {/* Version history Drawer & action Dialogs */}
                <VersionHistory
                    open={historyOpen}
                    onOpenChange={setHistoryOpen}
                    versions={impulse.versions}
                    timeZone={timeZone}
                    symbol={cur.symbol}
                />

                {token && (
                    <>
                        <ImpulseReviewDialog
                            open={reviewOpen}
                            onOpenChange={setReviewOpen}
                            impulse={impulse}
                            token={token}
                            timeZone={timeZone}
                            onCompleted={(updated) => refreshDetail(updated, '复核结果已保存。')}
                        />
                        <ImpulseRevisionDialog
                            open={reviseOpen}
                            onOpenChange={setReviseOpen}
                            impulse={impulse}
                            token={token}
                            timeZone={user?.timezone}
                            onCompleted={(updated) => refreshDetail(updated, '冲动修订已保存。')}
                        />
                        <ImpulseWithdrawDialog
                            open={withdrawOpen}
                            onOpenChange={setWithdrawOpen}
                            impulse={impulse}
                            token={token}
                            onCompleted={(updated) => refreshDetail(updated, '冲动记录已撤回。')}
                        />
                    </>
                )}
            </div>
        </PageFrame>
    )
}
