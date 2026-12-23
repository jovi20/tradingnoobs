'use client'

import { useCallback, useEffect, useMemo, useState } from 'react'
import Link from 'next/link'
import { BookOpen, ExternalLink, Link2, Pencil, Plus, Scale, Trash2 } from 'lucide-react'

import { useAuth } from '@/contexts/AuthContext'
import {
    researchAPI,
    type PositionResearchLinkItem,
    type ResearchBriefSummary,
} from '@/lib/api/research'
import {
    formatCoverageLabel,
    getTimingStatusMeta,
} from '@/lib/adapters/research'
import { CrossReviewPanel } from '@/components/research/CrossReviewPanel'
import { Button } from '@/components/ui/Button'
import { StatusPill } from '@/components/ui/StatusPill'
import { Surface } from '@/components/ui/Surface'

export interface PositionResearchEventOption {
    publicId: string
    label: string
}

interface PositionResearchSectionProps {
    positionPublicId: string
    events?: PositionResearchEventOption[]
}

export function PositionResearchSection({
    positionPublicId,
    events = [],
}: PositionResearchSectionProps) {
    const { token } = useAuth()
    const [links, setLinks] = useState<PositionResearchLinkItem[]>([])
    const [isLoading, setIsLoading] = useState(true)
    const [error, setError] = useState<string | null>(null)

    const [showCreateForm, setShowCreateForm] = useState(false)
    const [showCrossReview, setShowCrossReview] = useState(false)

    const [briefs, setBriefs] = useState<ResearchBriefSummary[]>([])
    const [isLoadingBriefs, setIsLoadingBriefs] = useState(false)
    const [selectedBriefId, setSelectedBriefId] = useState('')
    const [manualBriefId, setManualBriefId] = useState('')
    const [selectedEventId, setSelectedEventId] = useState('')
    const [excerpt, setExcerpt] = useState('')
    const [locator, setLocator] = useState('')
    const [personalPlan, setPersonalPlan] = useState('')
    const [isSaving, setIsSaving] = useState(false)
    const [formError, setFormError] = useState<string | null>(null)

    const [editingLinkId, setEditingLinkId] = useState<string | null>(null)
    const [editExcerpt, setEditExcerpt] = useState('')
    const [editPlan, setEditPlan] = useState('')
    const [isUpdating, setIsUpdating] = useState(false)

    useEffect(() => {
        if (!token || !positionPublicId) return
        let cancelled = false
        researchAPI
            .listPositionLinks(positionPublicId, token)
            .then((data) => {
                if (cancelled) return
                setLinks(data)
                setError(null)
            })
            .catch((err) => {
                if (cancelled) return
                setError(err instanceof Error ? err.message : '加载研究关联失败')
            })
            .finally(() => {
                if (!cancelled) setIsLoading(false)
            })
        return () => {
            cancelled = true
        }
    }, [positionPublicId, token])

    const ensureBriefsLoaded = useCallback(async () => {
        if (!token || briefs.length > 0 || isLoadingBriefs) return
        setIsLoadingBriefs(true)
        try {
            const feed = await researchAPI.index(token, { limit: 30 })
            setBriefs(feed.briefs)
            if (feed.briefs.length > 0 && !selectedBriefId) {
                setSelectedBriefId(feed.briefs[0].id)
            }
        } catch {
            // Allow manual brief_id fallback if feed is offline
        } finally {
            setIsLoadingBriefs(false)
        }
    }, [briefs.length, isLoadingBriefs, selectedBriefId, token])

    const selectedBrief = useMemo(
        () => briefs.find((item) => item.id === selectedBriefId) ?? null,
        [briefs, selectedBriefId],
    )

    const openCreateForm = () => {
        setShowCreateForm(true)
        setFormError(null)
        ensureBriefsLoaded()
    }

    const handleQuickFill = (value: string, nextLocator: string) => {
        setExcerpt(value)
        setLocator(nextLocator)
    }

    const handleCreate = async (event: React.FormEvent) => {
        event.preventDefault()
        if (!token) return
        const targetBriefId = (selectedBriefId || manualBriefId).trim()
        if (!targetBriefId) {
            setFormError('请选择一份 Finhub 研究报告，或手动输入报告编号（如 2026-12-14-morning）。')
            return
        }
        if (!excerpt.trim()) {
            setFormError('请填写要冻结保存的研究原文片段。')
            return
        }
        setIsSaving(true)
        setFormError(null)
        try {
            const created = await researchAPI.createPositionLink(
                positionPublicId,
                {
                    brief_id: targetBriefId,
                    position_event_public_id: selectedEventId || null,
                    excerpt: excerpt.trim(),
                    locator: locator.trim(),
                    personal_plan: personalPlan.trim(),
                    brief_date: selectedBrief?.date ?? null,
                    coverage_date: selectedBrief?.coverage_date ?? null,
                    brief_title: selectedBrief?.title ?? null,
                    archive_url: selectedBrief?.archive_url ?? null,
                    published_at: selectedBrief?.published_at ?? null,
                },
                token,
            )
            setLinks((prev) => {
                const exists = prev.some((item) => item.public_id === created.public_id)
                return exists
                    ? prev.map((item) => (item.public_id === created.public_id ? created : item))
                    : [created, ...prev]
            })
            setExcerpt('')
            setLocator('')
            setPersonalPlan('')
            setSelectedEventId('')
            setShowCreateForm(false)
        } catch (err) {
            setFormError(err instanceof Error ? err.message : '保存研究关联失败')
        } finally {
            setIsSaving(false)
        }
    }

    const startEdit = (link: PositionResearchLinkItem) => {
        setEditingLinkId(link.public_id)
        setEditExcerpt(link.excerpt)
        setEditPlan(link.personal_plan ?? '')
    }

    const handleUpdate = async (linkPublicId: string) => {
        if (!token || !editExcerpt.trim()) return
        setIsUpdating(true)
        try {
            const updated = await researchAPI.updatePositionLink(
                linkPublicId,
                {
                    excerpt: editExcerpt.trim(),
                    personal_plan: editPlan.trim(),
                },
                token,
            )
            setLinks((prev) => prev.map((item) => (item.public_id === linkPublicId ? updated : item)))
            setEditingLinkId(null)
        } catch (err) {
            setError(err instanceof Error ? err.message : '更新研究关联失败')
        } finally {
            setIsUpdating(false)
        }
    }

    const handleDelete = async (linkPublicId: string) => {
        if (!token) return
        try {
            await researchAPI.deletePositionLink(linkPublicId, token)
            setLinks((prev) => prev.filter((item) => item.public_id !== linkPublicId))
        } catch (err) {
            setError(err instanceof Error ? err.message : '删除研究关联失败')
        }
    }

    return (
        <div data-testid="position-research-section">
        <Surface className="space-y-4 p-5">
            <div className="flex flex-wrap items-start justify-between gap-3">
                <div className="space-y-1">
                    <div className="flex flex-wrap items-center gap-2">
                        <BookOpen className="h-4 w-4 text-ink" />
                        <h2 className="text-base font-semibold text-ink">关联研究与交叉复盘</h2>
                        <StatusPill tone="neutral">{`${links.length} 条研究引用`}</StatusPill>
                    </div>
                    <p className="text-xs leading-5 text-ink-muted">
                        将 Finhub 研究原文片段与本人计划关联到本笔交易，诚实标明「事前可用 / 事后补记 / 时序未知」，并可一键脱敏发给多模型复盘。
                    </p>
                </div>

                <div className="flex flex-wrap items-center gap-2">
                    <Button
                        type="button"
                        size="sm"
                        variant="secondary"
                        onClick={() => (showCreateForm ? setShowCreateForm(false) : openCreateForm())}
                    >
                        <Plus className="h-3.5 w-3.5" />
                        {showCreateForm ? '收起表单' : '关联研究'}
                    </Button>
                    <Button
                        type="button"
                        size="sm"
                        variant={showCrossReview ? 'primary' : 'secondary'}
                        onClick={() => setShowCrossReview((prev) => !prev)}
                    >
                        <Scale className="h-3.5 w-3.5" />
                        {showCrossReview ? '收起交叉复盘' : 'GPT × Gemini 交叉复盘'}
                    </Button>
                </div>
            </div>

            {showCreateForm && (
                <form
                    onSubmit={handleCreate}
                    className="space-y-3 rounded-xl border border-line-strong bg-canvas/70 p-4"
                    data-testid="position-research-link-form"
                >
                    <div className="grid gap-3 sm:grid-cols-2">
                        <div className="space-y-1">
                            <label htmlFor="research-link-brief" className="text-xs font-medium text-ink">
                                选择 Finhub 报告
                            </label>
                            {briefs.length > 0 ? (
                                <select
                                    id="research-link-brief"
                                    value={selectedBriefId}
                                    onChange={(e) => setSelectedBriefId(e.target.value)}
                                    className="w-full rounded-lg border border-line bg-panel px-3 py-2 text-xs text-ink focus:border-line-strong focus:outline-none"
                                >
                                    {briefs.map((item) => (
                                        <option key={item.id} value={item.id}>
                                            {`${item.date} ${item.label} · ${item.title}`}
                                        </option>
                                    ))}
                                </select>
                            ) : (
                                <input
                                    id="research-link-brief"
                                    type="text"
                                    value={manualBriefId}
                                    onChange={(e) => setManualBriefId(e.target.value)}
                                    maxLength={80}
                                    placeholder={isLoadingBriefs ? '正在读取 Finhub 列表…' : '输入报告 ID，如 2026-12-14-morning'}
                                    className="w-full rounded-lg border border-line bg-panel px-3 py-2 font-mono text-xs text-ink focus:border-line-strong focus:outline-none"
                                />
                            )}
                        </div>

                        {events.length > 0 && (
                            <div className="space-y-1">
                                <label htmlFor="research-link-event" className="text-xs font-medium text-ink">
                                    对应成交事件（选填）
                                </label>
                                <select
                                    id="research-link-event"
                                    value={selectedEventId}
                                    onChange={(e) => setSelectedEventId(e.target.value)}
                                    className="w-full rounded-lg border border-line bg-panel px-3 py-2 text-xs text-ink focus:border-line-strong focus:outline-none"
                                >
                                    <option value="">整笔持仓（默认按开仓时间判定时序）</option>
                                    {events.map((ev) => (
                                        <option key={ev.publicId} value={ev.publicId}>
                                            {ev.label}
                                        </option>
                                    ))}
                                </select>
                            </div>
                        )}
                    </div>

                    {selectedBrief?.call && (
                        <div className="flex flex-wrap items-center gap-2 text-xs">
                            <span className="text-ink-faint">快速摘录：</span>
                            <Button
                                type="button"
                                size="sm"
                                variant="ghost"
                                onClick={() => handleQuickFill(selectedBrief.call!.claim, 'call.claim')}
                            >
                                填入当时判断
                            </Button>
                            {selectedBrief.call.falsifier && (
                                <Button
                                    type="button"
                                    size="sm"
                                    variant="ghost"
                                    onClick={() => handleQuickFill(selectedBrief.call!.falsifier, 'call.falsifier')}
                                >
                                    填入证伪条件
                                </Button>
                            )}
                            {selectedBrief.call.basis && (
                                <Button
                                    type="button"
                                    size="sm"
                                    variant="ghost"
                                    onClick={() => handleQuickFill(selectedBrief.call!.basis, 'call.basis')}
                                >
                                    填入事前依据
                                </Button>
                            )}
                        </div>
                    )}

                    <div className="space-y-1">
                        <label htmlFor="research-link-excerpt" className="text-xs font-medium text-ink">
                            冻结保存的研究原文片段（必填）
                        </label>
                        <textarea
                            id="research-link-excerpt"
                            value={excerpt}
                            onChange={(e) => setExcerpt(e.target.value)}
                            rows={3}
                            maxLength={2000}
                            placeholder="粘贴该份报告中支撑或约束本笔操作的原话，例如禁追线、支撑位或失效条件…"
                            className="w-full rounded-lg border border-line bg-panel p-2.5 text-xs leading-5 text-ink focus:border-line-strong focus:outline-none"
                        />
                    </div>

                    <div className="space-y-1">
                        <label htmlFor="research-link-plan" className="text-xs font-medium text-ink">
                            本人计划 / 执行纪律（选填）
                        </label>
                        <textarea
                            id="research-link-plan"
                            value={personalPlan}
                            onChange={(e) => setPersonalPlan(e.target.value)}
                            rows={2}
                            maxLength={2000}
                            placeholder="写下当时你打算怎么做；若在成交后补录，系统会自动标明「事后补记」。"
                            className="w-full rounded-lg border border-line bg-panel p-2.5 text-xs leading-5 text-ink focus:border-line-strong focus:outline-none"
                        />
                    </div>

                    {formError && <p className="text-xs text-loss">{formError}</p>}

                    <div className="flex flex-wrap items-center justify-between gap-2 pt-1">
                        <span className="text-[11px] text-ink-faint">
                            系统将比对研究发布时间、成交时间与当前记录时间，诚实判定时序，不修改任何账本记录。
                        </span>
                        <div className="flex items-center gap-2">
                            <Button
                                type="button"
                                size="sm"
                                variant="ghost"
                                onClick={() => setShowCreateForm(false)}
                            >
                                取消
                            </Button>
                            <Button type="submit" size="sm" disabled={isSaving}>
                                <Link2 className="h-3.5 w-3.5" />
                                {isSaving ? '保存中…' : '保存研究关联'}
                            </Button>
                        </div>
                    </div>
                </form>
            )}

            {error && <p className="text-xs text-loss">{error}</p>}

            {isLoading ? (
                <p className="text-xs text-ink-faint">正在读取关联的研究片段…</p>
            ) : links.length === 0 ? (
                <div className="rounded-lg border border-dashed border-line bg-canvas/40 p-4 text-xs leading-5 text-ink-muted">
                    本笔交易尚未关联 Finhub 研究片段。点击右上角「关联研究」可冻结保存当时的核心判断，也可直接点击「GPT × Gemini 交叉复盘」对本笔成交事实与计划进行独立评审。
                </div>
            ) : (
                <div className="space-y-3">
                    {links.map((link) => {
                        const timing = getTimingStatusMeta(link.timing_status)
                        const isEditing = editingLinkId === link.public_id
                        return (
                            <div
                                key={link.public_id}
                                className="rounded-xl border border-line bg-canvas/50 p-4 space-y-2.5"
                            >
                                <div className="flex flex-wrap items-start justify-between gap-2">
                                    <div className="space-y-1">
                                        <div className="flex flex-wrap items-center gap-2">
                                            <Link
                                                href={`/research/${link.brief_id}`}
                                                className="text-sm font-semibold text-ink hover:underline"
                                            >
                                                {link.brief_title}
                                            </Link>
                                            <StatusPill tone={timing.tone}>{timing.label}</StatusPill>
                                            {link.is_plan_retroactive && (
                                                <StatusPill tone="warning">计划属事后补记</StatusPill>
                                            )}
                                        </div>
                                        <div className="flex flex-wrap items-center gap-x-3 gap-y-1 text-[11px] text-ink-faint tn-nums">
                                            <span>{link.brief_date}</span>
                                            <span>{formatCoverageLabel(link.coverage_date)}</span>
                                            <a
                                                href={link.archive_url}
                                                target="_blank"
                                                rel="noreferrer"
                                                className="inline-flex items-center gap-1 hover:text-ink"
                                            >
                                                Finhub 原站
                                                <ExternalLink className="h-3 w-3" />
                                            </a>
                                        </div>
                                    </div>

                                    <div className="flex items-center gap-1">
                                        <Button
                                            type="button"
                                            size="sm"
                                            variant="ghost"
                                            onClick={() => (isEditing ? setEditingLinkId(null) : startEdit(link))}
                                            aria-label="编辑研究关联"
                                        >
                                            <Pencil className="h-3.5 w-3.5" />
                                        </Button>
                                        <Button
                                            type="button"
                                            size="sm"
                                            variant="ghost"
                                            onClick={() => handleDelete(link.public_id)}
                                            aria-label="删除研究关联"
                                        >
                                            <Trash2 className="h-3.5 w-3.5" />
                                        </Button>
                                    </div>
                                </div>

                                {isEditing ? (
                                    <div className="space-y-2 pt-1">
                                        <textarea
                                            value={editExcerpt}
                                            onChange={(e) => setEditExcerpt(e.target.value)}
                                            rows={3}
                                            maxLength={2000}
                                            className="w-full rounded-lg border border-line bg-panel p-2 text-xs text-ink"
                                        />
                                        <textarea
                                            value={editPlan}
                                            onChange={(e) => setEditPlan(e.target.value)}
                                            rows={2}
                                            maxLength={2000}
                                            placeholder="本人计划 / 纪律（选填）"
                                            className="w-full rounded-lg border border-line bg-panel p-2 text-xs text-ink"
                                        />
                                        <div className="flex justify-end gap-2">
                                            <Button
                                                type="button"
                                                size="sm"
                                                variant="ghost"
                                                onClick={() => setEditingLinkId(null)}
                                            >
                                                取消
                                            </Button>
                                            <Button
                                                type="button"
                                                size="sm"
                                                onClick={() => handleUpdate(link.public_id)}
                                                disabled={isUpdating}
                                            >
                                                {isUpdating ? '保存中…' : '保存修改'}
                                            </Button>
                                        </div>
                                    </div>
                                ) : (
                                    <>
                                        <blockquote className="rounded-lg border-l-2 border-line-strong bg-panel px-3 py-2 text-xs leading-6 text-ink-soft">
                                            {link.excerpt}
                                        </blockquote>
                                        {link.personal_plan && (
                                            <p className="text-xs leading-5 text-ink-muted">
                                                <span className="font-semibold text-ink">本人计划：</span>
                                                {link.personal_plan}
                                            </p>
                                        )}
                                    </>
                                )}
                            </div>
                        )
                    })}
                </div>
            )}

            {showCrossReview && (
                <CrossReviewPanel
                    positionPublicId={positionPublicId}
                    title="本笔交易 · 脱敏交叉复盘"
                    onClose={() => setShowCrossReview(false)}
                />
            )}
        </Surface>
        </div>
    )
}
