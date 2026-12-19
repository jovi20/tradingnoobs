'use client'

import Link from 'next/link'
import { useState } from 'react'
import { useQueryClient } from '@tanstack/react-query'
import { CheckCircle2 } from 'lucide-react'

import { useAuth } from '@/contexts/AuthContext'
import { ContrarianPrompt } from '@/components/decisions/ContrarianPrompt'
import { ImpulseForm } from '@/components/decisions/ImpulseForm'
import { ImpulseMirror } from '@/components/decisions/ImpulseMirror'
import { Button } from '@/components/ui/Button'
import { PageFrame } from '@/components/ui/PageFrame'
import { StatusPill } from '@/components/ui/StatusPill'
import type { ContrarianAnswer, ImpulseDetail } from '@/lib/api/decisions'
import {
    formatCooldownRemaining,
    formatDecisionDateTime,
    getContrarianAnswerLabel,
    getDisplayStateMeta,
    getIntendedActionLabel,
    getMarketLabel,
    getTriggerTypeLabel,
} from '@/lib/adapters/decisions'

export default function NewImpulsePage() {
    const { token, user } = useAuth()
    const queryClient = useQueryClient()
    const timeZone = user?.timezone || 'UTC'

    const [contrarianAnswer, setContrarianAnswer] = useState<ContrarianAnswer | null>(null)
    const [savedImpulse, setSavedImpulse] = useState<ImpulseDetail | null>(null)

    const handleSaved = (detail: ImpulseDetail) => {
        if (token) {
            queryClient.setQueryData(['decision-impulse', token, detail.public_id], detail)
        }
        void queryClient.invalidateQueries({ queryKey: ['decisions-impulses'] })
        void queryClient.invalidateQueries({ queryKey: ['decisions-impulses-open'] })
        void queryClient.invalidateQueries({ queryKey: ['decisions-weekly-current'] })
        void queryClient.invalidateQueries({ queryKey: ['decision-mirror'] })
        setSavedImpulse(detail)
    }

    if (savedImpulse && token) {
        const stateMeta = getDisplayStateMeta(savedImpulse.display_state)
        return (
            <PageFrame density="normal">
                <div className="mx-auto w-full max-w-md space-y-5 py-2">
                    <section
                        aria-label="冲动已记录"
                        className="space-y-4 rounded-lg border border-line bg-panel p-5 shadow-panel dark:shadow-none"
                    >
                        <div className="flex items-start justify-between gap-3">
                            <div className="flex items-center gap-2">
                                <CheckCircle2 className="h-5 w-5 shrink-0 text-ink" />
                                <h1 className="text-lg font-semibold text-ink">已进入冷静期</h1>
                            </div>
                            <StatusPill tone={stateMeta.tone}>{stateMeta.label}</StatusPill>
                        </div>

                        <div className="space-y-1.5 rounded-md border border-line bg-canvas p-3.5 text-xs">
                            <div className="flex flex-wrap items-center gap-2">
                                <span className="font-mono text-sm font-semibold text-ink">
                                    {savedImpulse.current.symbol}
                                </span>
                                <span className="text-ink-faint">{getMarketLabel(savedImpulse.current.market)}</span>
                                <span className="text-ink-soft">
                                    {getIntendedActionLabel(savedImpulse.current.intended_action)} · {getTriggerTypeLabel(savedImpulse.current.trigger_type)}
                                </span>
                                {savedImpulse.entry_mode === 'BACKFILL' && (
                                    <StatusPill tone="warning">补记</StatusPill>
                                )}
                            </div>
                            <p className="text-ink-muted">
                                逆向回答：{getContrarianAnswerLabel(savedImpulse.contrarian_answer)}
                            </p>
                            <p className="tn-nums text-ink-muted">
                                冷静期至：{formatDecisionDateTime(savedImpulse.current.cooldown_until, timeZone)}
                                {' '}（{formatCooldownRemaining(savedImpulse.current.cooldown_until)}）
                            </p>
                        </div>

                        <div className="flex flex-wrap gap-2">
                            <Button asChild size="sm">
                                <Link href={`/decisions/${savedImpulse.public_id}`}>查看详情 / 复核</Link>
                            </Button>
                            <Button
                                type="button"
                                size="sm"
                                variant="secondary"
                                onClick={() => {
                                    setSavedImpulse(null)
                                    setContrarianAnswer(null)
                                }}
                            >
                                再记一条冲动
                            </Button>
                            <Button asChild size="sm" variant="ghost">
                                <Link href="/decisions">返回决策首页</Link>
                            </Button>
                        </div>
                    </section>

                    {/* Spec §7.1 & §7.3: 保存后在同一页展示镜像，默认折叠为一行摘要，点击展开 */}
                    <ImpulseMirror
                        symbol={savedImpulse.current.symbol}
                        market={savedImpulse.current.market}
                        token={token}
                        timeZone={timeZone}
                        defaultExpanded={false}
                    />
                </div>
            </PageFrame>
        )
    }

    if (!contrarianAnswer) {
        return (
            <PageFrame density="normal">
                <ContrarianPrompt onSelect={setContrarianAnswer} />
            </PageFrame>
        )
    }

    return (
        <PageFrame density="normal">
            {token && (
                <ImpulseForm
                    contrarianAnswer={contrarianAnswer}
                    token={token}
                    timeZone={user?.timezone}
                    onChangeContrarian={() => setContrarianAnswer(null)}
                    onSaved={handleSaved}
                />
            )}
        </PageFrame>
    )
}
