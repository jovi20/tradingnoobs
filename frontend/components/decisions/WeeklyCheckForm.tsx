'use client'

import { useRef, useState, type FormEvent } from 'react'

import { Button } from '@/components/ui/Button'
import { Callout } from '@/components/ui/Callout'
import { Input, Textarea } from '@/components/ui/Input'
import { StatusPill } from '@/components/ui/StatusPill'
import {
    decisionsAPI,
    type ImprovementAction,
    type ImprovementOut,
    type WeeklyCheckDetail,
    type WeeklyCurrentOut,
} from '@/lib/api/decisions'
import {
    formatDecisionApiError,
    formatDecisionDateTime,
    formatQuickBlockerReason,
    isWeekClosedError,
} from '@/lib/adapters/decisions'
import { cn } from '@/lib/cn'

interface WeeklyCheckFormProps {
    data: WeeklyCurrentOut
    token: string
    timeZone: string
    onSaved: (message: string) => void
    onWeekClosed: () => void
    onOpenVersions?: (check: WeeklyCheckDetail) => void
}

export function WeeklyCheckForm({
    data,
    token,
    timeZone,
    onSaved,
    onWeekClosed,
    onOpenVersions,
}: WeeklyCheckFormProps) {
    const existing = data.check
    if (!existing) {
        return (
            <CreateWeeklyCheckPanel
                key={data.week.week_start}
                data={data}
                token={token}
                onSaved={onSaved}
                onWeekClosed={onWeekClosed}
            />
        )
    }

    return (
        <ExistingWeeklyCheckPanel
            key={`${existing.public_id}:${existing.current.version_no}:${existing.current.status}`}
            check={existing}
            activeImprovement={data.active_improvement}
            token={token}
            timeZone={timeZone}
            onSaved={onSaved}
            onOpenVersions={onOpenVersions}
        />
    )
}

function CreateWeeklyCheckPanel({
    data,
    token,
    onSaved,
    onWeekClosed,
}: {
    data: WeeklyCurrentOut
    token: string
    onSaved: (message: string) => void
    onWeekClosed: () => void
}) {
    const activeImprovement = data.active_improvement
    const [wentWell, setWentWell] = useState('')
    const [recurringIssue, setRecurringIssue] = useState('')
    const [improvementAction, setImprovementAction] = useState<ImprovementAction>(
        activeImprovement ? 'KEEP' : 'NONE',
    )
    const [improvementText, setImprovementText] = useState('')

    const [quickError, setQuickError] = useState('')
    const [quickBusy, setQuickBusy] = useState(false)
    const quickRetryRef = useRef<{ payload: string; key: string } | null>(null)

    const [formError, setFormError] = useState('')
    const [formBusy, setFormBusy] = useState(false)
    const formRetryRef = useRef<{ payload: string; key: string } | null>(null)

    const blockers = data.quick_eligible.blocking_reasons ?? []

    async function handleQuickComplete() {
        if (quickBusy) return
        setQuickError('')
        const payload = {
            week_start: data.week.week_start,
            mode: 'QUICK_NO_CHANGE' as const,
            went_well: '',
            recurring_issue: '',
            improvement: activeImprovement
                ? {
                    action: 'KEEP' as const,
                    expected_active_public_id: activeImprovement.public_id,
                }
                : { action: 'NONE' as const },
        }
        const serialized = JSON.stringify(payload)
        if (quickRetryRef.current?.payload !== serialized) {
            quickRetryRef.current = { payload: serialized, key: crypto.randomUUID() }
        }

        setQuickBusy(true)
        try {
            await decisionsAPI.createWeekly(payload, quickRetryRef.current.key, token)
            quickRetryRef.current = null
            onSaved('本周零成交周检已一键完成。')
        } catch (err) {
            if (isWeekClosedError(err)) {
                quickRetryRef.current = null
                onWeekClosed()
                return
            }
            setQuickError(formatDecisionApiError(err, '零成交一键完成未通过，请查看原因。'))
        } finally {
            setQuickBusy(false)
        }
    }

    async function handleFullSubmit(event: FormEvent) {
        event.preventDefault()
        if (formBusy) return
        setFormError('')

        const trimmedImprovement = improvementText.trim()
        if (improvementAction === 'REPLACE' && !trimmedImprovement) {
            setFormError('选择「设置 / 替换为新改进项」时必须填写改进项内容。')
            return
        }

        const payload = {
            week_start: data.week.week_start,
            mode: 'FULL' as const,
            went_well: wentWell.trim(),
            recurring_issue: recurringIssue.trim(),
            improvement: improvementAction === 'KEEP' && activeImprovement
                ? { action: 'KEEP' as const, expected_active_public_id: activeImprovement.public_id }
                : improvementAction === 'REPLACE'
                    ? { action: 'REPLACE' as const, text: trimmedImprovement }
                    : { action: 'NONE' as const },
        }

        const serialized = JSON.stringify(payload)
        if (formRetryRef.current?.payload !== serialized) {
            formRetryRef.current = { payload: serialized, key: crypto.randomUUID() }
        }

        setFormBusy(true)
        try {
            await decisionsAPI.createWeekly(payload, formRetryRef.current.key, token)
            formRetryRef.current = null
            onSaved('本周周检已保存，当前汇总计数已冻结。')
        } catch (err) {
            if (isWeekClosedError(err)) {
                formRetryRef.current = null
                onWeekClosed()
                return
            }
            setFormError(formatDecisionApiError(err, '保存本周周检失败，请重试。'))
        } finally {
            setFormBusy(false)
        }
    }

    return (
        <section
            aria-label="完成本周周检"
            className="space-y-5 rounded-lg border border-line bg-panel p-5 shadow-panel dark:shadow-none"
        >
            {/* Quick zero-trade completion card */}
            <div className="space-y-3 rounded-md border border-line bg-canvas p-4">
                <div className="flex flex-wrap items-start justify-between gap-3">
                    <div className="min-w-0">
                        <div className="flex flex-wrap items-center gap-2">
                            <h2 className="text-sm font-semibold text-ink">零成交一键完成</h2>
                            <StatusPill tone={data.quick_eligible.eligible ? 'review' : 'neutral'}>
                                {data.quick_eligible.eligible ? '满足条件' : '不满足条件'}
                            </StatusPill>
                        </div>
                        <p className="mt-1 text-xs leading-5 text-ink-muted">
                            仅当本周有效成交为 0、新建冲动为 0、待复核冲动为 0，且沿用或不设改进项时可用。
                        </p>
                    </div>
                    <Button
                        type="button"
                        size="sm"
                        variant={data.quick_eligible.eligible ? 'primary' : 'secondary'}
                        loading={quickBusy}
                        onClick={handleQuickComplete}
                    >
                        零成交一键完成
                    </Button>
                </div>

                {!data.quick_eligible.eligible && blockers.length > 0 && (
                    <div className="rounded bg-panel-subtle px-3 py-2 text-xs text-ink-muted">
                        <p className="font-medium text-ink-soft">当前未满足项：</p>
                        <ul className="mt-1 list-disc space-y-0.5 pl-4">
                            {blockers.map((reason) => (
                                <li key={reason}>{formatQuickBlockerReason(reason)}</li>
                            ))}
                        </ul>
                    </div>
                )}

                {quickError && (
                    <div role="alert">
                        <Callout kind="error">{quickError}</Callout>
                    </div>
                )}
            </div>

            {/* Full weekly check form */}
            <form onSubmit={handleFullSubmit} className="space-y-4" noValidate>
                <div>
                    <h2 className="text-base font-semibold text-ink">本周复盘结论</h2>
                    <p className="mt-0.5 text-xs text-ink-muted">
                        保存后将冻结本周汇总快照。只能为当前周创建周检，跨周后需刷新。
                    </p>
                </div>

                <div className="space-y-1.5">
                    <label htmlFor="weekly-went-well" className="block text-xs font-semibold text-ink-soft">
                        这周做对的一件事（选填）
                    </label>
                    <Textarea
                        id="weekly-went-well"
                        maxLength={1000}
                        value={wentWell}
                        onChange={(e) => setWentWell(e.target.value)}
                        placeholder="哪怕没有成交，忍住一次追高或按计划观望也值得记下来。"
                        className="min-h-20"
                    />
                </div>

                <div className="space-y-1.5">
                    <label htmlFor="weekly-recurring-issue" className="block text-xs font-semibold text-ink-soft">
                        重复出现的问题（选填）
                    </label>
                    <Textarea
                        id="weekly-recurring-issue"
                        maxLength={1000}
                        value={recurringIssue}
                        onChange={(e) => setRecurringIssue(e.target.value)}
                        placeholder="有没有反复出现的冲动触发源、遗漏的理由或执行偏差？"
                        className="min-h-20"
                    />
                </div>

                <ImprovementSelector
                    activeImprovement={activeImprovement}
                    action={improvementAction}
                    onChangeAction={setImprovementAction}
                    text={improvementText}
                    onChangeText={setImprovementText}
                />

                {formError && (
                    <div role="alert">
                        <Callout kind="error">{formError}</Callout>
                    </div>
                )}

                <Button type="submit" loading={formBusy}>
                    保存本周周检
                </Button>
            </form>
        </section>
    )
}

function ExistingWeeklyCheckPanel({
    check,
    activeImprovement,
    token,
    timeZone,
    onSaved,
    onOpenVersions,
}: {
    check: WeeklyCheckDetail
    activeImprovement: ImprovementOut | null
    token: string
    timeZone: string
    onSaved: (message: string) => void
    onOpenVersions?: (check: WeeklyCheckDetail) => void
}) {
    const [mode, setMode] = useState<'view' | 'revise' | 'withdraw' | 'restore'>('view')
    const [wentWell, setWentWell] = useState(check.current.went_well || '')
    const [recurringIssue, setRecurringIssue] = useState(check.current.recurring_issue || '')
    const [improvementAction, setImprovementAction] = useState<ImprovementAction>(
        activeImprovement ? 'KEEP' : 'NONE',
    )
    const [improvementText, setImprovementText] = useState('')
    // Spec §7.1: 所有原因输入框必填，无默认文案
    const [reason, setReason] = useState('')
    const [error, setError] = useState('')
    const [busy, setBusy] = useState(false)
    const retryRef = useRef<{ payload: string; key: string } | null>(null)

    const isWithdrawn = check.current.status === 'WITHDRAWN'

    const switchMode = (nextMode: 'view' | 'revise' | 'withdraw' | 'restore') => {
        setReason('')
        setError('')
        retryRef.current = null
        if (nextMode === 'revise') {
            setWentWell(check.current.went_well || '')
            setRecurringIssue(check.current.recurring_issue || '')
            setImprovementAction(activeImprovement ? 'KEEP' : 'NONE')
            setImprovementText('')
        }
        setMode(nextMode)
    }

    async function handleRevise(event: FormEvent) {
        event.preventDefault()
        if (busy) return
        setError('')
        const trimmedReason = reason.trim()
        if (!trimmedReason) {
            setError('修订周检必须填写修订原因。')
            return
        }
        const trimmedImprovement = improvementText.trim()
        if (improvementAction === 'REPLACE' && !trimmedImprovement) {
            setError('请填写新改进项内容。')
            return
        }

        const payload = {
            expected_version: check.current.version_no,
            mode: 'FULL' as const,
            went_well: wentWell.trim(),
            recurring_issue: recurringIssue.trim(),
            improvement: improvementAction === 'KEEP' && activeImprovement
                ? { action: 'KEEP' as const, expected_active_public_id: activeImprovement.public_id }
                : improvementAction === 'REPLACE'
                    ? { action: 'REPLACE' as const, text: trimmedImprovement }
                    : { action: 'NONE' as const },
            reason: trimmedReason,
        }
        const serialized = JSON.stringify(payload)
        if (retryRef.current?.payload !== serialized) {
            retryRef.current = { payload: serialized, key: crypto.randomUUID() }
        }

        setBusy(true)
        try {
            await decisionsAPI.reviseWeekly(check.public_id, payload, retryRef.current.key, token)
            retryRef.current = null
            setMode('view')
            onSaved('周检修订已保存，并按该周时间范围重新冻结快照。')
        } catch (err) {
            setError(formatDecisionApiError(err, '修订周检失败，请重试。'))
        } finally {
            setBusy(false)
        }
    }

    async function handleWithdrawOrRestore(event: FormEvent, action: 'withdraw' | 'restore') {
        event.preventDefault()
        if (busy) return
        setError('')
        const trimmedReason = reason.trim()
        if (!trimmedReason) {
            setError(action === 'withdraw' ? '撤回周检必须填写撤回原因。' : '恢复周检必须填写恢复原因。')
            return
        }

        const payload = {
            expected_version: check.current.version_no,
            reason: trimmedReason,
        }
        const serialized = JSON.stringify({ action, ...payload })
        if (retryRef.current?.payload !== serialized) {
            retryRef.current = { payload: serialized, key: crypto.randomUUID() }
        }

        setBusy(true)
        try {
            if (action === 'withdraw') {
                await decisionsAPI.withdrawWeekly(check.public_id, payload, retryRef.current.key, token)
                onSaved('周检已撤回（原版本保留；改进项需单独处理）。')
            } else {
                await decisionsAPI.restoreWeekly(check.public_id, payload, retryRef.current.key, token)
                onSaved('周检已恢复为已完成。')
            }
            retryRef.current = null
            setMode('view')
        } catch (err) {
            setError(formatDecisionApiError(err, '操作失败，请重试。'))
        } finally {
            setBusy(false)
        }
    }

    return (
        <section
            aria-label="周检记录状态"
            className="space-y-4 rounded-lg border border-line bg-panel p-5 shadow-panel dark:shadow-none"
        >
            <div className="flex flex-wrap items-start justify-between gap-3">
                <div className="space-y-1">
                    <div className="flex flex-wrap items-center gap-2">
                        <h2 className="text-base font-semibold text-ink">周检记录</h2>
                        <StatusPill tone={isWithdrawn ? 'warning' : 'review'}>
                            {isWithdrawn ? '已撤回' : '已完成'}
                        </StatusPill>
                        <StatusPill tone="neutral">
                            {check.current.completion_mode === 'QUICK_NO_CHANGE' ? '零成交一键完成' : '完整周检'}
                        </StatusPill>
                    </div>
                    <p className="tn-nums text-xs text-ink-faint">
                        第 {check.current.version_no} 版 · 保存于 {formatDecisionDateTime(check.current.recorded_at, timeZone)}
                    </p>
                </div>

                <div className="flex flex-wrap gap-2">
                    {onOpenVersions && (
                        <Button size="sm" variant="outline" onClick={() => onOpenVersions(check)}>
                            版本历史（<span className="tn-nums">{check.versions.length}</span>）
                        </Button>
                    )}
                    {!isWithdrawn && (
                        <>
                            <Button size="sm" variant="secondary" onClick={() => switchMode('revise')}>
                                修订
                            </Button>
                            <Button size="sm" variant="ghost" onClick={() => switchMode('withdraw')}>
                                撤回
                            </Button>
                        </>
                    )}
                    {isWithdrawn && (
                        <Button size="sm" variant="secondary" onClick={() => switchMode('restore')}>
                            恢复周检
                        </Button>
                    )}
                </div>
            </div>

            {mode === 'view' && (
                <div className="space-y-3 rounded-md border border-line bg-canvas p-4 text-sm">
                    {isWithdrawn && (
                        <Callout kind="warning" title="该周检已撤回">
                            同一周不可重建；如需恢复，请点击上方「恢复周检」并填写原因。
                            {check.current.reason && <p className="mt-1">撤回原因：{check.current.reason}</p>}
                        </Callout>
                    )}
                    <div>
                        <p className="text-xs font-semibold text-ink-faint">做对的一件事</p>
                        <p className="mt-1 break-words text-ink-soft">
                            {check.current.went_well || '（未填写）'}
                        </p>
                    </div>
                    <div>
                        <p className="text-xs font-semibold text-ink-faint">重复出现的问题</p>
                        <p className="mt-1 break-words text-ink-soft">
                            {check.current.recurring_issue || '（未填写）'}
                        </p>
                    </div>
                    {check.current.improvement_public_id && (
                        <div>
                            <p className="text-xs font-semibold text-ink-faint">保存当时的活跃改进项</p>
                            <p className="mt-1 break-words text-ink-soft">
                                {activeImprovement?.public_id === check.current.improvement_public_id
                                    ? activeImprovement.current.text
                                    : <span className="font-mono text-xs">{check.current.improvement_public_id}</span>}
                            </p>
                        </div>
                    )}
                </div>
            )}

            {mode === 'revise' && (
                <form onSubmit={handleRevise} className="space-y-4 rounded-md border border-line-strong bg-canvas p-4" noValidate>
                    <h3 className="text-sm font-semibold text-ink">修订周检</h3>
                    <div className="space-y-1.5">
                        <label htmlFor="weekly-revise-well" className="block text-xs font-semibold text-ink-soft">
                            这周做对的一件事
                        </label>
                        <Textarea
                            id="weekly-revise-well"
                            maxLength={1000}
                            value={wentWell}
                            onChange={(e) => setWentWell(e.target.value)}
                            className="min-h-20"
                        />
                    </div>
                    <div className="space-y-1.5">
                        <label htmlFor="weekly-revise-issue" className="block text-xs font-semibold text-ink-soft">
                            重复出现的问题
                        </label>
                        <Textarea
                            id="weekly-revise-issue"
                            maxLength={1000}
                            value={recurringIssue}
                            onChange={(e) => setRecurringIssue(e.target.value)}
                            className="min-h-20"
                        />
                    </div>
                    <ImprovementSelector
                        activeImprovement={activeImprovement}
                        action={improvementAction}
                        onChangeAction={setImprovementAction}
                        text={improvementText}
                        onChangeText={setImprovementText}
                    />
                    <div className="space-y-1.5">
                        <label htmlFor="weekly-revise-reason" className="block text-xs font-semibold text-ink-soft">
                            修订原因 <span className="text-loss">*</span>
                        </label>
                        <Input
                            id="weekly-revise-reason"
                            required
                            maxLength={300}
                            value={reason}
                            onChange={(e) => setReason(e.target.value)}
                            placeholder="请写明修订周检的原因"
                        />
                    </div>
                    {error && <div role="alert"><Callout kind="error">{error}</Callout></div>}
                    <div className="flex flex-wrap gap-2">
                        <Button type="submit" size="sm" loading={busy}>保存修订</Button>
                        <Button type="button" size="sm" variant="ghost" disabled={busy} onClick={() => switchMode('view')}>
                            取消
                        </Button>
                    </div>
                </form>
            )}

            {(mode === 'withdraw' || mode === 'restore') && (
                <form
                    onSubmit={(e) => handleWithdrawOrRestore(e, mode)}
                    className="space-y-3 rounded-md border border-line-strong bg-canvas p-4"
                    noValidate
                >
                    <h3 className="text-sm font-semibold text-ink">
                        {mode === 'withdraw' ? '撤回周检' : '恢复周检'}
                    </h3>
                    <p className="text-xs leading-5 text-ink-muted">
                        {mode === 'withdraw'
                            ? '撤回周检不会撤回它创建的改进项，改进项需要单独撤回。原有版本完整保留。'
                            : '恢复后该周检将重新变为「已完成」状态，并追加一个新版本。'}
                    </p>
                    <div className="space-y-1">
                        <label htmlFor="weekly-action-reason" className="block text-xs font-semibold text-ink-soft">
                            {mode === 'withdraw' ? '撤回原因' : '恢复原因'} <span className="text-loss">*</span>
                        </label>
                        <Input
                            id="weekly-action-reason"
                            required
                            maxLength={300}
                            value={reason}
                            onChange={(e) => setReason(e.target.value)}
                            placeholder={mode === 'withdraw' ? '请写明撤回原因' : '请写明恢复原因'}
                        />
                    </div>
                    {error && <div role="alert"><Callout kind="error">{error}</Callout></div>}
                    <div className="flex flex-wrap gap-2">
                        <Button
                            type="submit"
                            size="sm"
                            variant={mode === 'withdraw' ? 'danger' : 'primary'}
                            loading={busy}
                        >
                            {mode === 'withdraw' ? '确认撤回' : '确认恢复'}
                        </Button>
                        <Button type="button" size="sm" variant="ghost" disabled={busy} onClick={() => switchMode('view')}>
                            取消
                        </Button>
                    </div>
                </form>
            )}
        </section>
    )
}

function ImprovementSelector({
    activeImprovement,
    action,
    onChangeAction,
    text,
    onChangeText,
}: {
    activeImprovement: ImprovementOut | null
    action: ImprovementAction
    onChangeAction: (action: ImprovementAction) => void
    text: string
    onChangeText: (text: string) => void
}) {
    const options: Array<{ value: ImprovementAction; label: string; hint: string }> = activeImprovement
        ? [
            { value: 'KEEP', label: '沿用当前改进项', hint: activeImprovement.current.text },
            { value: 'REPLACE', label: '替换为新改进项', hint: '旧项将标记为已替代，始终只保留一条活跃项' },
            { value: 'NONE', label: '本次不调整改进项', hint: '保持当前列表不变' },
        ]
        : [
            { value: 'REPLACE', label: '设置一条新改进项', hint: '作为接下来唯一聚焦的活跃改进项' },
            { value: 'NONE', label: '暂不设置改进项', hint: '本周不新增改进项' },
        ]

    return (
        <div className="space-y-2.5">
            <p className="text-xs font-semibold text-ink-soft">唯一活跃改进项</p>
            <div className="grid gap-2" role="group" aria-label="选择改进项处理方式">
                {options.map((option) => (
                    <button
                        key={option.value}
                        type="button"
                        aria-pressed={action === option.value}
                        onClick={() => onChangeAction(option.value)}
                        className={cn(
                            'rounded-md border px-3.5 py-2.5 text-left transition-colors',
                            action === option.value
                                ? 'border-ink bg-panel-subtle'
                                : 'border-line bg-canvas hover:border-line-strong',
                        )}
                    >
                        <p className="text-xs font-semibold text-ink">{option.label}</p>
                        <p className="mt-0.5 line-clamp-2 break-words text-[11px] text-ink-muted">{option.hint}</p>
                    </button>
                ))}
            </div>

            {action === 'REPLACE' && (
                <div className="space-y-1">
                    <label htmlFor="weekly-new-improvement-text" className="block text-xs font-semibold text-ink-soft">
                        新改进项内容（1–300 字）<span className="text-loss">*</span>
                    </label>
                    <Input
                        id="weekly-new-improvement-text"
                        required
                        maxLength={300}
                        value={text}
                        onChange={(e) => onChangeText(e.target.value)}
                        placeholder="例如：暴涨超过 5% 的标的当天不追买，先记冲动等 24 小时"
                    />
                </div>
            )}
        </div>
    )
}
