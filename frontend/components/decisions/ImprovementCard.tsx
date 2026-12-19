'use client'

import Link from 'next/link'
import { useRef, useState, type FormEvent } from 'react'

import { Button } from '@/components/ui/Button'
import { Callout } from '@/components/ui/Callout'
import { Input, Textarea } from '@/components/ui/Input'
import { StatusPill } from '@/components/ui/StatusPill'
import { decisionsAPI, type ImprovementOut } from '@/lib/api/decisions'
import { formatDecisionApiError, formatDecisionDateTime } from '@/lib/adapters/decisions'

interface ImprovementCardProps {
    activeImprovement: ImprovementOut | null
    token: string
    timeZone: string
    onUpdated: () => void
    showWeeklyLink?: boolean
}

export function ImprovementCard({
    activeImprovement,
    token,
    timeZone,
    onUpdated,
    showWeeklyLink = false,
}: ImprovementCardProps) {
    const [mode, setMode] = useState<'view' | 'revise' | 'withdraw'>('view')
    const [text, setText] = useState('')
    // Spec §7.1: 原因必填，无默认文案
    const [reason, setReason] = useState('')
    const [error, setError] = useState('')
    const [busy, setBusy] = useState(false)
    const retryRef = useRef<{ payload: string; key: string } | null>(null)

    const openRevise = () => {
        if (!activeImprovement) return
        setText(activeImprovement.current.text)
        setReason('')
        setError('')
        retryRef.current = null
        setMode('revise')
    }

    const openWithdraw = () => {
        setReason('')
        setError('')
        retryRef.current = null
        setMode('withdraw')
    }

    async function handleRevise(event: FormEvent) {
        event.preventDefault()
        if (!activeImprovement || busy) return
        setError('')

        const trimmedText = text.trim()
        const trimmedReason = reason.trim()
        if (!trimmedText) {
            setError('改进项内容不能为空。')
            return
        }
        if (!trimmedReason) {
            setError('请填写修改改进项的原因。')
            return
        }

        const payload = {
            expected_version: activeImprovement.current.version_no,
            text: trimmedText,
            reason: trimmedReason,
        }
        const serialized = JSON.stringify(payload)
        if (retryRef.current?.payload !== serialized) {
            retryRef.current = { payload: serialized, key: crypto.randomUUID() }
        }

        setBusy(true)
        try {
            await decisionsAPI.reviseImprovement(
                activeImprovement.public_id,
                payload,
                retryRef.current.key,
                token,
            )
            retryRef.current = null
            setMode('view')
            onUpdated()
        } catch (err) {
            setError(formatDecisionApiError(err, '修改改进项失败，请重试。'))
        } finally {
            setBusy(false)
        }
    }

    async function handleWithdraw(event: FormEvent) {
        event.preventDefault()
        if (!activeImprovement || busy) return
        setError('')

        const trimmedReason = reason.trim()
        if (!trimmedReason) {
            setError('请填写撤回改进项的原因。')
            return
        }

        const payload = {
            expected_version: activeImprovement.current.version_no,
            reason: trimmedReason,
        }
        const serialized = JSON.stringify(payload)
        if (retryRef.current?.payload !== serialized) {
            retryRef.current = { payload: serialized, key: crypto.randomUUID() }
        }

        setBusy(true)
        try {
            await decisionsAPI.withdrawImprovement(
                activeImprovement.public_id,
                payload,
                retryRef.current.key,
                token,
            )
            retryRef.current = null
            setMode('view')
            onUpdated()
        } catch (err) {
            setError(formatDecisionApiError(err, '撤回改进项失败，请重试。'))
        } finally {
            setBusy(false)
        }
    }

    return (
        <section
            aria-label="当前唯一活跃改进项"
            className="rounded-lg border border-line bg-panel p-5 shadow-panel dark:shadow-none"
        >
            <div className="flex flex-wrap items-start justify-between gap-3">
                <div>
                    <p className="text-[11px] font-semibold uppercase tracking-[0.16em] text-ink-faint">
                        唯一活跃改进项
                    </p>
                    <h2 className="mt-1 text-base font-semibold text-ink">当前聚焦的一件事</h2>
                </div>
                {activeImprovement ? (
                    <StatusPill tone="review">{`活跃 · 第 ${activeImprovement.current.version_no} 版`}</StatusPill>
                ) : (
                    <StatusPill tone="neutral">暂未设置</StatusPill>
                )}
            </div>

            {!activeImprovement ? (
                <div className="mt-3 flex flex-wrap items-center justify-between gap-3 rounded-md border border-dashed border-line-strong bg-panel-subtle/50 p-3.5 text-sm text-ink-muted">
                    <p>当前没有活跃改进项。在周检时可以设定一条，每次只保留唯一一条正在执行的改进项。</p>
                    {showWeeklyLink && (
                        <Button asChild size="sm" variant="secondary">
                            <Link href="/decisions/weekly">去周检设置</Link>
                        </Button>
                    )}
                </div>
            ) : mode === 'view' ? (
                <div className="mt-3 space-y-3">
                    <p className="break-words rounded-md bg-panel-subtle px-4 py-3 text-sm font-medium leading-6 text-ink">
                        {activeImprovement.current.text}
                    </p>
                    <div className="flex flex-wrap items-center justify-between gap-2 text-xs text-ink-faint">
                        <span className="tn-nums">
                            更新于 {formatDecisionDateTime(activeImprovement.current.recorded_at, timeZone)}
                        </span>
                        <div className="flex flex-wrap gap-2">
                            <Button size="sm" variant="secondary" onClick={openRevise}>
                                修改文字
                            </Button>
                            <Button size="sm" variant="ghost" onClick={openWithdraw}>
                                撤回改进项
                            </Button>
                        </div>
                    </div>
                </div>
            ) : mode === 'revise' ? (
                <form onSubmit={handleRevise} className="mt-3 space-y-3" noValidate>
                    <div className="space-y-1">
                        <label htmlFor="improvement-revise-text" className="block text-xs font-semibold text-ink-soft">
                            改进项内容 <span className="text-loss">*</span>
                        </label>
                        <Textarea
                            id="improvement-revise-text"
                            required
                            maxLength={300}
                            value={text}
                            onChange={(e) => setText(e.target.value)}
                            className="min-h-20"
                        />
                    </div>
                    <div className="space-y-1">
                        <label htmlFor="improvement-revise-reason" className="block text-xs font-semibold text-ink-soft">
                            修改原因 <span className="text-loss">*</span>
                        </label>
                        <Input
                            id="improvement-revise-reason"
                            required
                            maxLength={300}
                            value={reason}
                            onChange={(e) => setReason(e.target.value)}
                            placeholder="请写明为什么要修改文字"
                        />
                    </div>
                    {error && (
                        <div role="alert">
                            <Callout kind="error">{error}</Callout>
                        </div>
                    )}
                    <div className="flex flex-wrap gap-2">
                        <Button type="submit" size="sm" loading={busy}>保存修改</Button>
                        <Button type="button" size="sm" variant="ghost" disabled={busy} onClick={() => setMode('view')}>
                            取消
                        </Button>
                    </div>
                </form>
            ) : (
                <form onSubmit={handleWithdraw} className="mt-3 space-y-3" noValidate>
                    <p className="text-xs leading-5 text-ink-muted">
                        撤回后当前将没有活跃改进项，历史记录仍保留在导出中。
                    </p>
                    <div className="space-y-1">
                        <label htmlFor="improvement-withdraw-reason" className="block text-xs font-semibold text-ink-soft">
                            撤回原因 <span className="text-loss">*</span>
                        </label>
                        <Input
                            id="improvement-withdraw-reason"
                            required
                            maxLength={300}
                            value={reason}
                            onChange={(e) => setReason(e.target.value)}
                            placeholder="请写明撤回这条改进项的原因"
                        />
                    </div>
                    {error && (
                        <div role="alert">
                            <Callout kind="error">{error}</Callout>
                        </div>
                    )}
                    <div className="flex flex-wrap gap-2">
                        <Button type="submit" size="sm" variant="danger" loading={busy}>确认撤回</Button>
                        <Button type="button" size="sm" variant="ghost" disabled={busy} onClick={() => setMode('view')}>
                            取消
                        </Button>
                    </div>
                </form>
            )}
        </section>
    )
}
