'use client'

import { useEffect, useState } from 'react'
import Link from 'next/link'
import { ClipboardCheck, Pencil, Plus, Scale, Trash2 } from 'lucide-react'

import { useAuth } from '@/contexts/AuthContext'
import {
    researchAPI,
    type LinkablePositionOption,
    type ResearchBriefDetailResponse,
    type ResearchExecutionCheckItem,
    type ResearchExecutionStatus,
    type ResearchPlanTiming,
} from '@/lib/api/research'
import {
    EXECUTION_STATUS_OPTIONS,
    PLAN_TIMING_OPTIONS,
    formatPlanTimingLabel,
    getExecutionStatusMeta,
} from '@/lib/adapters/research'
import { CrossReviewPanel } from '@/components/research/CrossReviewPanel'
import { Button } from '@/components/ui/Button'
import { StatusPill } from '@/components/ui/StatusPill'
import { Surface } from '@/components/ui/Surface'

interface BriefExecutionCheckSectionProps {
    brief: ResearchBriefDetailResponse
}

export function BriefExecutionCheckSection({ brief }: BriefExecutionCheckSectionProps) {
    const { token } = useAuth()
    const [checks, setChecks] = useState<ResearchExecutionCheckItem[]>([])
    const [positions, setPositions] = useState<LinkablePositionOption[]>([])
    const [isLoading, setIsLoading] = useState(true)
    const [error, setError] = useState<string | null>(null)

    const [showForm, setShowForm] = useState(false)
    const [editingId, setEditingId] = useState<string | null>(null)
    const [activeReviewCheckId, setActiveReviewCheckId] = useState<string | null>(null)

    const [subjectLabel, setSubjectLabel] = useState('')
    const [excerpt, setExcerpt] = useState(brief.call?.claim ?? brief.summary ?? '')
    const [personalPlan, setPersonalPlan] = useState('')
    const [planTiming, setPlanTiming] = useState<ResearchPlanTiming>('PRE_TRADE')
    const [executionStatus, setExecutionStatus] = useState<ResearchExecutionStatus>('NO_ACTION_PLANNED')
    const [reflectionNote, setReflectionNote] = useState('')
    const [nextImprovement, setNextImprovement] = useState('')
    const [linkedPositionIds, setLinkedPositionIds] = useState<string[]>([])
    const [isSaving, setIsSaving] = useState(false)
    const [formError, setFormError] = useState<string | null>(null)

    useEffect(() => {
        if (!token) return
        let cancelled = false
        Promise.all([
            researchAPI.listChecks(token, { brief_id: brief.id, limit: 50 }),
            researchAPI.listLinkablePositions(token),
        ])
            .then(([checkRows, positionRows]) => {
                if (cancelled) return
                setChecks(checkRows)
                setPositions(positionRows)
                setError(null)
            })
            .catch((err) => {
                if (cancelled) return
                setError(err instanceof Error ? err.message : '加载盘后核对记录失败')
            })
            .finally(() => {
                if (!cancelled) setIsLoading(false)
            })
        return () => {
            cancelled = true
        }
    }, [brief.id, token])

    const resetForm = () => {
        setEditingId(null)
        setSubjectLabel('')
        setExcerpt(brief.call?.claim ?? brief.summary ?? '')
        setPersonalPlan('')
        setPlanTiming('PRE_TRADE')
        setExecutionStatus('NO_ACTION_PLANNED')
        setReflectionNote('')
        setNextImprovement('')
        setLinkedPositionIds([])
        setFormError(null)
    }

    const openCreate = () => {
        resetForm()
        setShowForm(true)
    }

    const openEdit = (item: ResearchExecutionCheckItem) => {
        setEditingId(item.public_id)
        setSubjectLabel(item.subject_label ?? '')
        setExcerpt(item.excerpt)
        setPersonalPlan(item.personal_plan ?? '')
        setPlanTiming(item.plan_timing)
        setExecutionStatus(item.execution_status)
        setReflectionNote(item.reflection_note ?? '')
        setNextImprovement(item.next_improvement ?? '')
        setLinkedPositionIds(item.linked_position_public_ids)
        setFormError(null)
        setShowForm(true)
    }

    const togglePosition = (truthId: string) => {
        setLinkedPositionIds((prev) =>
            prev.includes(truthId) ? prev.filter((item) => item !== truthId) : [...prev, truthId],
        )
    }

    const handleSubmit = async (event: React.FormEvent) => {
        event.preventDefault()
        if (!token) return
        if (!excerpt.trim()) {
            setFormError('请填写需要核对的研究判断或纪律片段。')
            return
        }
        setIsSaving(true)
        setFormError(null)
        try {
            if (editingId) {
                const updated = await researchAPI.updateCheck(
                    editingId,
                    {
                        subject_label: subjectLabel.trim() || null,
                        excerpt: excerpt.trim(),
                        personal_plan: personalPlan.trim() || null,
                        plan_timing: planTiming,
                        execution_status: executionStatus,
                        reflection_note: reflectionNote.trim() || null,
                        next_improvement: nextImprovement.trim() || null,
                        linked_position_public_ids: linkedPositionIds,
                    },
                    token,
                )
                setChecks((prev) => prev.map((item) => (item.public_id === editingId ? updated : item)))
            } else {
                const created = await researchAPI.createCheck(
                    {
                        brief_id: brief.id,
                        subject_label: subjectLabel.trim() || null,
                        excerpt: excerpt.trim(),
                        personal_plan: personalPlan.trim() || null,
                        plan_timing: planTiming,
                        execution_status: executionStatus,
                        reflection_note: reflectionNote.trim() || null,
                        next_improvement: nextImprovement.trim() || null,
                        linked_position_public_ids: linkedPositionIds,
                        brief_date: brief.date,
                        coverage_date: brief.coverage_date,
                        source_revision: brief.source_revision,
                    },
                    token,
                )
                setChecks((prev) => [created, ...prev])
            }
            setShowForm(false)
            resetForm()
        } catch (err) {
            setFormError(err instanceof Error ? err.message : '保存盘后核对失败')
        } finally {
            setIsSaving(false)
        }
    }

    const handleDelete = async (checkPublicId: string) => {
        if (!token) return
        try {
            await researchAPI.deleteCheck(checkPublicId, token)
            setChecks((prev) => prev.filter((item) => item.public_id !== checkPublicId))
            if (activeReviewCheckId === checkPublicId) {
                setActiveReviewCheckId(null)
            }
        } catch (err) {
            setError(err instanceof Error ? err.message : '删除核对记录失败')
        }
    }

    return (
        <div id="execution-check" data-testid="brief-execution-check-section">
        <Surface className="space-y-4 p-5 sm:p-6">
            <div className="flex flex-wrap items-start justify-between gap-3">
                <div className="space-y-1">
                    <div className="flex flex-wrap items-center gap-2">
                        <ClipboardCheck className="h-4 w-4 text-ink" />
                        <h2 className="text-base font-semibold text-ink">盘后执行核对</h2>
                        <StatusPill tone="neutral">{`${checks.length} 条记录`}</StatusPill>
                    </div>
                    <p className="text-xs leading-5 text-ink-muted">
                        研究对错由 Finhub 独立核对；这里记录你本人有没有守住纪律——即使当天零成交（如按计划不追高或犹豫错过），也可以单独记录并交叉复盘。
                    </p>
                </div>

                <Button
                    type="button"
                    size="sm"
                    variant={showForm ? 'secondary' : 'primary'}
                    onClick={() => (showForm ? setShowForm(false) : openCreate())}
                >
                    <Plus className="h-3.5 w-3.5" />
                    {showForm ? '收起表单' : '记录盘后核对'}
                </Button>
            </div>

            {showForm && (
                <form
                    onSubmit={handleSubmit}
                    className="space-y-4 rounded-xl border border-line-strong bg-canvas/70 p-4"
                    data-testid="execution-check-form"
                >
                    <div className="grid gap-3 sm:grid-cols-2">
                        <div className="space-y-1">
                            <label htmlFor="check-subject" className="text-xs font-medium text-ink">
                                核对标的 / 主题（选填）
                            </label>
                            <input
                                id="check-subject"
                                type="text"
                                value={subjectLabel}
                                onChange={(e) => setSubjectLabel(e.target.value)}
                                maxLength={120}
                                placeholder="例如：MU / 总体仓位 / 溢价禁追纪律"
                                className="w-full rounded-lg border border-line bg-panel px-3 py-2 text-xs text-ink focus:border-line-strong focus:outline-none"
                            />
                        </div>

                        <div className="space-y-1">
                            <span className="text-xs font-medium text-ink">计划形成时机</span>
                            <div className="grid grid-cols-2 gap-2">
                                {PLAN_TIMING_OPTIONS.map((opt) => (
                                    <button
                                        key={opt.value}
                                        type="button"
                                        onClick={() => setPlanTiming(opt.value)}
                                        className={`rounded-lg border px-3 py-2 text-left text-xs transition-colors ${
                                            planTiming === opt.value
                                                ? 'border-line-strong bg-panel-subtle font-medium text-ink'
                                                : 'border-line bg-panel text-ink-muted hover:border-line-strong'
                                        }`}
                                    >
                                        <div>{opt.label}</div>
                                    </button>
                                ))}
                            </div>
                        </div>
                    </div>

                    <div className="space-y-1.5">
                        <div className="flex flex-wrap items-center justify-between gap-2">
                            <label htmlFor="check-excerpt" className="text-xs font-medium text-ink">
                                对应的研究判断 / 纪律片段（必填）
                            </label>
                            {brief.call && (
                                <div className="flex flex-wrap gap-1">
                                    <Button
                                        type="button"
                                        size="sm"
                                        variant="ghost"
                                        onClick={() => setExcerpt(brief.call!.claim)}
                                    >
                                        填入当时判断
                                    </Button>
                                    {brief.call.falsifier && (
                                        <Button
                                            type="button"
                                            size="sm"
                                            variant="ghost"
                                            onClick={() => setExcerpt(brief.call!.falsifier)}
                                        >
                                            填入证伪条件
                                        </Button>
                                    )}
                                </div>
                            )}
                        </div>
                        <textarea
                            id="check-excerpt"
                            value={excerpt}
                            onChange={(e) => setExcerpt(e.target.value)}
                            rows={2}
                            maxLength={2000}
                            className="w-full rounded-lg border border-line bg-panel p-2.5 text-xs leading-5 text-ink focus:border-line-strong focus:outline-none"
                        />
                    </div>

                    <div className="space-y-1.5">
                        <span className="text-xs font-medium text-ink">实际执行判定</span>
                        <div className="grid gap-2 sm:grid-cols-2 lg:grid-cols-3">
                            {EXECUTION_STATUS_OPTIONS.map((opt) => (
                                <button
                                    key={opt.value}
                                    type="button"
                                    onClick={() => setExecutionStatus(opt.value)}
                                    className={`rounded-lg border p-2.5 text-left transition-colors ${
                                        executionStatus === opt.value
                                            ? 'border-line-strong bg-panel-subtle text-ink'
                                            : 'border-line bg-panel text-ink-muted hover:border-line-strong'
                                    }`}
                                >
                                    <div className="text-xs font-semibold">{opt.label}</div>
                                    <div className="mt-0.5 text-[11px] leading-4 text-ink-faint">
                                        {opt.description}
                                    </div>
                                </button>
                            ))}
                        </div>
                    </div>

                    <div className="grid gap-3 sm:grid-cols-2">
                        <div className="space-y-1">
                            <label htmlFor="check-plan" className="text-xs font-medium text-ink">
                                本人原定计划（选填）
                            </label>
                            <textarea
                                id="check-plan"
                                value={personalPlan}
                                onChange={(e) => setPersonalPlan(e.target.value)}
                                rows={2}
                                maxLength={2000}
                                placeholder="例如：溢价超 45% 不追；跌破支撑才减仓"
                                className="w-full rounded-lg border border-line bg-panel p-2.5 text-xs leading-5 text-ink focus:border-line-strong focus:outline-none"
                            />
                        </div>
                        <div className="space-y-1">
                            <label htmlFor="check-reflection" className="text-xs font-medium text-ink">
                                盘后自检说明（选填）
                            </label>
                            <textarea
                                id="check-reflection"
                                value={reflectionNote}
                                onChange={(e) => setReflectionNote(e.target.value)}
                                rows={2}
                                maxLength={4000}
                                placeholder="当天实际发生了什么、情绪如何、为什么做到或没做到？"
                                className="w-full rounded-lg border border-line bg-panel p-2.5 text-xs leading-5 text-ink focus:border-line-strong focus:outline-none"
                            />
                        </div>
                    </div>

                    <div className="space-y-1">
                        <label htmlFor="check-improvement" className="text-xs font-medium text-ink">
                            下一次可验证改进（选填，1 条具体规则）
                        </label>
                        <input
                            id="check-improvement"
                            type="text"
                            value={nextImprovement}
                            onChange={(e) => setNextImprovement(e.target.value)}
                            maxLength={2000}
                            placeholder="例如：下单前先在持仓页写下禁追线并核对最新溢价"
                            className="w-full rounded-lg border border-line bg-panel px-3 py-2 text-xs text-ink focus:border-line-strong focus:outline-none"
                        />
                    </div>

                    {positions.length > 0 && (
                        <div className="space-y-1.5">
                            <span className="text-xs font-medium text-ink">
                                关联交易记录（可选，零成交观望请保持不选）
                            </span>
                            <div className="flex flex-wrap gap-2">
                                {positions.slice(0, 12).map((pos) => {
                                    const checked = linkedPositionIds.includes(pos.truthPositionPublicId)
                                    return (
                                        <label
                                            key={pos.truthPositionPublicId}
                                            className={`inline-flex cursor-pointer items-center gap-1.5 rounded-lg border px-2.5 py-1 text-xs transition-colors ${
                                                checked
                                                    ? 'border-line-strong bg-panel-subtle font-medium text-ink'
                                                    : 'border-line bg-panel text-ink-muted hover:border-line-strong'
                                            }`}
                                        >
                                            <input
                                                type="checkbox"
                                                checked={checked}
                                                onChange={() => togglePosition(pos.truthPositionPublicId)}
                                                className="h-3.5 w-3.5 rounded border-line"
                                            />
                                            <span className="font-medium">{pos.symbol}</span>
                                            <span className="text-[11px] text-ink-faint">
                                                {pos.direction} · {pos.status}
                                            </span>
                                        </label>
                                    )
                                })}
                            </div>
                        </div>
                    )}

                    {formError && <p className="text-xs text-loss">{formError}</p>}

                    <div className="flex justify-end gap-2">
                        <Button
                            type="button"
                            size="sm"
                            variant="ghost"
                            onClick={() => {
                                setShowForm(false)
                                resetForm()
                            }}
                        >
                            取消
                        </Button>
                        <Button type="submit" size="sm" disabled={isSaving}>
                            {isSaving ? '保存中…' : editingId ? '保存修改' : '保存盘后核对'}
                        </Button>
                    </div>
                </form>
            )}

            {error && <p className="text-xs text-loss">{error}</p>}

            {isLoading ? (
                <p className="text-xs text-ink-faint">正在加载盘后核对记录…</p>
            ) : checks.length === 0 ? (
                <div className="rounded-lg border border-dashed border-line bg-canvas/40 p-4 text-xs leading-5 text-ink-muted">
                    这份报告尚未记录本人执行核对。收盘后花 1 分钟记录「按计划执行 / 按纪律观望 / 执行偏离」，月底即可统计自己的执行进步趋势。
                </div>
            ) : (
                <div className="space-y-3">
                    {checks.map((item) => {
                        const statusMeta = getExecutionStatusMeta(item.execution_status)
                        const isReviewOpen = activeReviewCheckId === item.public_id
                        return (
                            <div
                                key={item.public_id}
                                className="rounded-xl border border-line bg-canvas/50 p-4 space-y-3"
                            >
                                <div className="flex flex-wrap items-start justify-between gap-2">
                                    <div className="flex flex-wrap items-center gap-2">
                                        <StatusPill tone={statusMeta.tone}>{statusMeta.label}</StatusPill>
                                        <StatusPill tone={item.plan_timing === 'PRE_TRADE' ? 'neutral' : 'warning'}>
                                            {formatPlanTimingLabel(item.plan_timing)}
                                        </StatusPill>
                                        {item.subject_label && (
                                            <span className="text-sm font-semibold text-ink">
                                                {item.subject_label}
                                            </span>
                                        )}
                                        {item.linked_position_public_ids.length === 0 && (
                                            <span className="text-[11px] text-ink-faint">零成交核对</span>
                                        )}
                                    </div>

                                    <div className="flex items-center gap-1">
                                        <Button
                                            type="button"
                                            size="sm"
                                            variant={isReviewOpen ? 'primary' : 'secondary'}
                                            onClick={() =>
                                                setActiveReviewCheckId(isReviewOpen ? null : item.public_id)
                                            }
                                        >
                                            <Scale className="h-3.5 w-3.5" />
                                            {isReviewOpen ? '收起复盘' : 'GPT × Gemini 复盘'}
                                        </Button>
                                        <Button
                                            type="button"
                                            size="sm"
                                            variant="ghost"
                                            onClick={() => openEdit(item)}
                                            aria-label="编辑核对记录"
                                        >
                                            <Pencil className="h-3.5 w-3.5" />
                                        </Button>
                                        <Button
                                            type="button"
                                            size="sm"
                                            variant="ghost"
                                            onClick={() => handleDelete(item.public_id)}
                                            aria-label="删除核对记录"
                                        >
                                            <Trash2 className="h-3.5 w-3.5" />
                                        </Button>
                                    </div>
                                </div>

                                <blockquote className="rounded-lg border-l-2 border-line-strong bg-panel px-3 py-2 text-xs leading-6 text-ink-soft">
                                    {item.excerpt}
                                </blockquote>

                                <div className="space-y-1.5 text-xs leading-5 text-ink-muted">
                                    {item.personal_plan && (
                                        <p>
                                            <span className="font-semibold text-ink">本人计划：</span>
                                            {item.personal_plan}
                                        </p>
                                    )}
                                    {item.reflection_note && (
                                        <p>
                                            <span className="font-semibold text-ink">盘后自检：</span>
                                            {item.reflection_note}
                                        </p>
                                    )}
                                    {item.next_improvement && (
                                        <p>
                                            <span className="font-semibold text-ink">下一次改进：</span>
                                            {item.next_improvement}
                                        </p>
                                    )}
                                </div>

                                {item.linked_position_public_ids.length > 0 && (
                                    <div className="flex flex-wrap items-center gap-2 pt-1 text-xs">
                                        <span className="text-ink-faint">关联交易：</span>
                                        {item.linked_position_public_ids.map((pid) => {
                                            const matched = positions.find((p) => p.truthPositionPublicId === pid)
                                            return (
                                                <Link
                                                    key={pid}
                                                    href={`/positions/${pid}`}
                                                    className="rounded-md border border-line bg-panel px-2 py-0.5 text-xs font-medium text-ink hover:border-line-strong"
                                                >
                                                    {matched ? `${matched.symbol} (${matched.direction})` : pid.slice(0, 8)}
                                                </Link>
                                            )
                                        })}
                                    </div>
                                )}

                                {isReviewOpen && (
                                    <CrossReviewPanel
                                        checkPublicId={item.public_id}
                                        positionPublicId={item.linked_position_public_ids[0] ?? null}
                                        title={`盘后核对 · ${item.subject_label || brief.date} 交叉复盘`}
                                        onClose={() => setActiveReviewCheckId(null)}
                                    />
                                )}
                            </div>
                        )
                    })}
                </div>
            )}
        </Surface>
        </div>
    )
}
