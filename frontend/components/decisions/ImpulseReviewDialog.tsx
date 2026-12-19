'use client'

import { useRef, useState, type FormEvent } from 'react'

import { TradeEventPicker } from '@/components/decisions/TradeEventPicker'
import { Button } from '@/components/ui/Button'
import { Callout } from '@/components/ui/Callout'
import {
    Dialog,
    DialogContent,
    DialogDescription,
    DialogFooter,
    DialogHeader,
    DialogTitle,
} from '@/components/ui/Dialog'
import { Input, Textarea } from '@/components/ui/Input'
import {
    decisionsAPI,
    type ImpulseDetail,
    type ImpulseReviewInput,
    type ReviewJudgement,
    type ReviewOutcome,
} from '@/lib/api/decisions'
import {
    formatDecisionApiError,
    REVIEW_JUDGEMENT_OPTIONS,
} from '@/lib/adapters/decisions'
import { cn } from '@/lib/cn'

interface ImpulseReviewDialogProps {
    open: boolean
    onOpenChange: (open: boolean) => void
    impulse: ImpulseDetail
    token: string
    timeZone: string
    onCompleted: (updated: ImpulseDetail) => void
}

const OUTCOME_OPTIONS: ReadonlyArray<{ value: ReviewOutcome; label: string; hint: string }> = [
    { value: 'ABANDONED', label: '放弃', hint: '最终没有执行这笔交易' },
    { value: 'EXECUTED', label: '已执行（关联成交）', hint: '已执行，并关联本人已入账的有效成交' },
    { value: 'EXECUTED_PENDING_LINK', label: '已执行 · 待关联', hint: '已执行，但成交尚未入账或稍后再关联' },
]

export function ImpulseReviewDialog(props: ImpulseReviewDialogProps) {
    if (!props.open) return null
    return <ImpulseReviewDialogContent {...props} />
}

function ImpulseReviewDialogContent({
    open,
    onOpenChange,
    impulse,
    token,
    timeZone,
    onCompleted,
}: ImpulseReviewDialogProps) {
    const isReReview = impulse.current.status !== 'OPEN'
    const initialOutcome: ReviewOutcome = impulse.current.status === 'EXECUTED'
        ? 'EXECUTED'
        : impulse.current.status === 'EXECUTED_PENDING_LINK'
            ? 'EXECUTED_PENDING_LINK'
            : 'ABANDONED'

    const [outcome, setOutcome] = useState<ReviewOutcome>(initialOutcome)
    const [selectedEventIds, setSelectedEventIds] = useState<string[]>(() =>
        impulse.current.links.map((link) => link.position_event_public_id),
    )
    const [pendingLinkNote, setPendingLinkNote] = useState(impulse.current.pending_link_note || '')
    const [judgement, setJudgement] = useState<ReviewJudgement | ''>(impulse.current.judgement ?? '')
    const [reviewNote, setReviewNote] = useState(impulse.current.review_note || '')
    // Spec §7.1: 所有原因输入框必填，无默认文案
    const [reason, setReason] = useState('')
    const [error, setError] = useState('')
    const [busy, setBusy] = useState(false)
    const retryRef = useRef<{ payload: string; key: string } | null>(null)

    const dialogTitle = impulse.current.status === 'ARCHIVED_UNREVIEWED'
        ? '迟到复核冲动'
        : isReReview
            ? '修改复核结果'
            : '复核冲动结果'

    async function handleSubmit(event: FormEvent) {
        event.preventDefault()
        if (busy) return
        setError('')

        if (outcome === 'EXECUTED' && selectedEventIds.length === 0) {
            setError('选择「已执行（关联成交）」时至少需要关联 1 笔有效成交；若暂未入账，请改选「已执行 · 待关联」。')
            return
        }

        const trimmedPendingNote = pendingLinkNote.trim()
        if (outcome === 'EXECUTED_PENDING_LINK' && !trimmedPendingNote) {
            setError('选择「已执行 · 待关联」时必须填写待关联说明（例如：港股，记账未开放）。')
            return
        }

        const trimmedReason = reason.trim()
        if (isReReview && !trimmedReason) {
            setError('改判或迟到复核时必须填写原因。')
            return
        }

        const payload: ImpulseReviewInput = {
            expected_version: impulse.current.version_no,
            outcome,
            position_event_public_ids: outcome === 'EXECUTED' ? selectedEventIds : [],
            pending_link_note: outcome === 'EXECUTED_PENDING_LINK' ? trimmedPendingNote : '',
            judgement: judgement || null,
            review_note: reviewNote.trim(),
            reason: isReReview ? trimmedReason : '',
        }

        const serialized = JSON.stringify(payload)
        if (retryRef.current?.payload !== serialized) {
            retryRef.current = { payload: serialized, key: crypto.randomUUID() }
        }

        setBusy(true)
        try {
            const updated = await decisionsAPI.reviewImpulse(
                impulse.public_id,
                payload,
                retryRef.current.key,
                token,
            )
            retryRef.current = null
            onCompleted(updated)
            onOpenChange(false)
        } catch (err) {
            setError(formatDecisionApiError(err, '提交复核失败，请重试。'))
        } finally {
            setBusy(false)
        }
    }

    return (
        <Dialog open={open} onOpenChange={onOpenChange}>
            <DialogContent size="lg" className="max-h-[88vh] overflow-y-auto p-5 sm:p-6">
                <DialogHeader>
                    <DialogTitle>{dialogTitle}</DialogTitle>
                    <DialogDescription>
                        将作为第 <span className="tn-nums">{impulse.current.version_no + 1}</span> 版追加保存，原有版本完整保留，不会改动任何账务记录。
                    </DialogDescription>
                </DialogHeader>

                <form onSubmit={handleSubmit} className="space-y-4" noValidate>
                    <div className="space-y-2">
                        <p className="text-xs font-semibold text-ink-soft">复核结果</p>
                        <div className="grid gap-2" role="group" aria-label="选择复核结果">
                            {OUTCOME_OPTIONS.map((item) => {
                                const active = outcome === item.value
                                return (
                                    <button
                                        key={item.value}
                                        type="button"
                                        aria-pressed={active}
                                        onClick={() => setOutcome(item.value)}
                                        className={cn(
                                            'rounded-md border px-3.5 py-2.5 text-left transition-colors',
                                            active
                                                ? 'border-ink bg-panel-subtle'
                                                : 'border-line bg-canvas hover:border-line-strong',
                                        )}
                                    >
                                        <p className="text-sm font-semibold text-ink">{item.label}</p>
                                        <p className="mt-0.5 text-xs text-ink-muted">{item.hint}</p>
                                    </button>
                                )
                            })}
                        </div>
                    </div>

                    {outcome === 'EXECUTED' && (
                        <TradeEventPicker
                            token={token}
                            timeZone={timeZone}
                            impulseSymbol={impulse.current.symbol}
                            impulseMarket={impulse.current.market}
                            occurredAt={impulse.occurred_at}
                            existingLinks={impulse.current.links}
                            selectedIds={selectedEventIds}
                            onChangeSelectedIds={setSelectedEventIds}
                            onSwitchToPendingLink={() => setOutcome('EXECUTED_PENDING_LINK')}
                        />
                    )}

                    {outcome === 'EXECUTED_PENDING_LINK' && (
                        <div className="space-y-1.5">
                            <label htmlFor="review-pending-link-note" className="block text-xs font-semibold text-ink-soft">
                                待关联说明 <span className="text-loss">*</span>
                            </label>
                            <Input
                                id="review-pending-link-note"
                                required
                                maxLength={300}
                                value={pendingLinkNote}
                                onChange={(e) => setPendingLinkNote(e.target.value)}
                                placeholder="例如：港股，记账未开放；或晚点导入成交后再关联"
                            />
                        </div>
                    )}

                    <div className="space-y-1.5">
                        <p className="text-xs font-semibold text-ink-soft">
                            自我判断（选填，系统不自动填写）
                        </p>
                        <div className="flex flex-wrap gap-2" role="group" aria-label="选择自我判断">
                            <button
                                type="button"
                                aria-pressed={judgement === ''}
                                onClick={() => setJudgement('')}
                                className={cn(
                                    'rounded-md border px-3 py-1.5 text-xs font-medium transition-colors',
                                    judgement === ''
                                        ? 'border-ink bg-ink text-canvas'
                                        : 'border-line bg-canvas text-ink-muted hover:border-line-strong',
                                )}
                            >
                                暂不判断
                            </button>
                            {REVIEW_JUDGEMENT_OPTIONS.map((option) => (
                                <button
                                    key={option.value}
                                    type="button"
                                    aria-pressed={judgement === option.value}
                                    onClick={() => setJudgement(option.value)}
                                    className={cn(
                                        'rounded-md border px-3 py-1.5 text-xs font-medium transition-colors',
                                        judgement === option.value
                                            ? 'border-ink bg-ink text-canvas'
                                            : 'border-line bg-canvas text-ink-muted hover:border-line-strong',
                                    )}
                                >
                                    {option.label}
                                </button>
                            ))}
                        </div>
                    </div>

                    <div className="space-y-1.5">
                        <label htmlFor="review-note" className="block text-xs font-semibold text-ink-soft">
                            复核备注（选填）
                        </label>
                        <Textarea
                            id="review-note"
                            maxLength={1000}
                            value={reviewNote}
                            onChange={(e) => setReviewNote(e.target.value)}
                            placeholder="冷静之后怎么看这次冲动？"
                            className="min-h-20"
                        />
                    </div>

                    {isReReview && (
                        <div className="space-y-1.5">
                            <label htmlFor="review-change-reason" className="block text-xs font-semibold text-ink-soft">
                                改判原因 <span className="text-loss">*</span>
                            </label>
                            <Input
                                id="review-change-reason"
                                required
                                maxLength={300}
                                value={reason}
                                onChange={(e) => setReason(e.target.value)}
                                placeholder="请写明修改复核结果或迟到复核的原因"
                            />
                        </div>
                    )}

                    {error && (
                        <div role="alert">
                            <Callout kind="error">{error}</Callout>
                        </div>
                    )}

                    <DialogFooter className="flex-wrap">
                        <Button type="button" variant="ghost" disabled={busy} onClick={() => onOpenChange(false)}>
                            取消
                        </Button>
                        <Button type="submit" loading={busy}>
                            保存复核结果
                        </Button>
                    </DialogFooter>
                </form>
            </DialogContent>
        </Dialog>
    )
}
