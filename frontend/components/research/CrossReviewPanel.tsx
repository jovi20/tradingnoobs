'use client'

import { useCallback, useEffect, useMemo, useState } from 'react'
import Link from 'next/link'
import { Check, Copy, RefreshCcw, Scale, ShieldCheck, X } from 'lucide-react'

import { useAuth } from '@/contexts/AuthContext'
import {
    researchAPI,
    type CrossReviewPreviewResponse,
    type PersonalAICompareResultItem,
    type PersonalAIProfileSummary,
} from '@/lib/api/research'
import { formatUsageSummary } from '@/lib/adapters/research'
import { ResearchMarkdown } from '@/components/research/ResearchMarkdown'
import { Button } from '@/components/ui/Button'
import { StatusPill } from '@/components/ui/StatusPill'

interface CrossReviewPanelProps {
    positionPublicId?: string | null
    checkPublicId?: string | null
    title?: string
    onClose?: () => void
}

function protocolBadgeLabel(protocol: PersonalAIProfileSummary['protocol']): string {
    if (protocol === 'gemini') return 'Gemini'
    if (protocol === 'responses') return 'Responses'
    return 'Chat'
}

function pickDefaultProfileIds(profiles: PersonalAIProfileSummary[]): string[] {
    const enabled = profiles.filter((item) => item.enabled)
    if (enabled.length === 0) return []
    const nonGemini = enabled.find((item) => item.protocol !== 'gemini')
    const gemini = enabled.find((item) => item.protocol === 'gemini')
    if (nonGemini && gemini) {
        return [nonGemini.id, gemini.id]
    }
    return enabled.slice(0, 2).map((item) => item.id)
}

export function CrossReviewPanel({
    positionPublicId = null,
    checkPublicId = null,
    title = '脱敏复盘与多模型交叉评审',
    onClose,
}: CrossReviewPanelProps) {
    const { token } = useAuth()
    const [preview, setPreview] = useState<CrossReviewPreviewResponse | null>(null)
    const [promptText, setPromptText] = useState('')
    const [isLoadingPreview, setIsLoadingPreview] = useState(true)
    const [previewError, setPreviewError] = useState<string | null>(null)

    const [profiles, setProfiles] = useState<PersonalAIProfileSummary[] | null>(null)
    const [isLoadingProfiles, setIsLoadingProfiles] = useState(true)
    const [selectedIds, setSelectedIds] = useState<string[]>([])

    const [isRunning, setIsRunning] = useState(false)
    const [runError, setRunError] = useState<string | null>(null)
    const [results, setResults] = useState<PersonalAICompareResultItem[]>([])
    const [copiedPrompt, setCopiedPrompt] = useState(false)
    const [copiedResultId, setCopiedResultId] = useState<string | null>(null)

    const [reloadNonce, setReloadNonce] = useState(0)

    const handleRegenerate = useCallback(() => {
        setIsLoadingPreview(true)
        setPreviewError(null)
        setReloadNonce((n) => n + 1)
    }, [])

    useEffect(() => {
        if (!token) return
        let cancelled = false
        researchAPI
            .previewCrossReview(
                {
                    position_public_id: positionPublicId || undefined,
                    check_public_id: checkPublicId || undefined,
                },
                token,
            )
            .then((data) => {
                if (cancelled) return
                setPreview(data)
                setPromptText(data.prompt_text)
                setPreviewError(null)
            })
            .catch((err) => {
                if (cancelled) return
                setPreviewError(err instanceof Error ? err.message : '生成脱敏复盘预览失败')
            })
            .finally(() => {
                if (!cancelled) setIsLoadingPreview(false)
            })
        return () => {
            cancelled = true
        }
    }, [checkPublicId, positionPublicId, reloadNonce, token])

    useEffect(() => {
        if (!token) return
        let cancelled = false
        researchAPI
            .listPersonalAIProfiles(token)
            .then((list) => {
                if (cancelled) return
                setProfiles(list)
                if (list) {
                    setSelectedIds(pickDefaultProfileIds(list))
                }
            })
            .finally(() => {
                if (!cancelled) setIsLoadingProfiles(false)
            })
        return () => {
            cancelled = true
        }
    }, [token])

    const enabledProfiles = useMemo(
        () => (profiles ?? []).filter((item) => item.enabled),
        [profiles],
    )

    const toggleProfile = (id: string) => {
        setSelectedIds((prev) => {
            if (prev.includes(id)) {
                return prev.filter((item) => item !== id)
            }
            if (prev.length >= 4) return prev
            return [...prev, id]
        })
    }

    const handleCopyPrompt = async () => {
        if (!promptText.trim()) return
        try {
            await navigator.clipboard.writeText(promptText)
            setCopiedPrompt(true)
            setTimeout(() => setCopiedPrompt(false), 1800)
        } catch {
            setRunError('浏览器未允许复制，请手动全选文本框内容复制。')
        }
    }

    const handleCopyResult = async (profileId: string, text: string) => {
        try {
            await navigator.clipboard.writeText(text)
            setCopiedResultId(profileId)
            setTimeout(() => setCopiedResultId(null), 1800)
        } catch {
            // ignore clipboard denial
        }
    }

    const handleRunReview = async () => {
        if (!token) return
        const trimmed = promptText.trim()
        if (!trimmed) {
            setRunError('请先确认要发送的脱敏复盘内容。')
            return
        }
        if (selectedIds.length === 0) {
            setRunError('请至少选择一个已启用的模型配置。')
            return
        }

        setIsRunning(true)
        setRunError(null)
        setResults([])

        try {
            if (selectedIds.length >= 2) {
                const response = await researchAPI.runPersonalAICompare(
                    { profile_ids: selectedIds, text: trimmed },
                    token,
                )
                setResults(response.results)
            } else {
                const targetId = selectedIds[0]
                const profile = enabledProfiles.find((item) => item.id === targetId)
                const started = Date.now()
                const single = await researchAPI.runPersonalAISingle(targetId, trimmed, token)
                setResults([
                    {
                        profile_id: targetId,
                        label: profile?.label ?? targetId,
                        model: profile?.model ?? '',
                        protocol: profile?.protocol ?? 'chat',
                        effort: profile?.effort ?? 'default',
                        ok: true,
                        message: single.message,
                        error: null,
                        duration_ms: single.duration_ms ?? Date.now() - started,
                        usage: single.usage ?? null,
                    },
                ])
            }
        } catch (err) {
            setRunError(err instanceof Error ? err.message : '模型调用失败，请稍后重试')
        } finally {
            setIsRunning(false)
        }
    }

    return (
        <div
            className="space-y-4 rounded-xl border border-line-strong bg-canvas/80 p-4 sm:p-5"
            data-testid="cross-review-panel"
        >
            <div className="flex flex-wrap items-start justify-between gap-3">
                <div className="space-y-1">
                    <div className="flex flex-wrap items-center gap-2">
                        <Scale className="h-4 w-4 text-ink" />
                        <h3 className="text-sm font-semibold text-ink">{title}</h3>
                        <StatusPill tone="positive">发送前可审阅</StatusPill>
                    </div>
                    <p className="text-xs leading-5 text-ink-muted">
                        先核对下方脱敏文本，确认不含隐私信息后再发送给模型；模型仅做独立复盘评审，不回写账本或交易事实。
                    </p>
                </div>

                <div className="flex items-center gap-2">
                    <Button
                        type="button"
                        size="sm"
                        variant="ghost"
                        onClick={handleRegenerate}
                        disabled={isLoadingPreview}
                    >
                        <RefreshCcw className="h-3.5 w-3.5" />
                        重新生成
                    </Button>
                    {onClose && (
                        <Button type="button" size="sm" variant="ghost" onClick={onClose} aria-label="收起复盘面板">
                            <X className="h-4 w-4" />
                        </Button>
                    )}
                </div>
            </div>

            {isLoadingPreview ? (
                <p className="text-xs text-ink-faint">正在整理脱敏证据…</p>
            ) : previewError ? (
                <div className="rounded-lg border border-loss/30 bg-loss/8 p-3 text-xs text-loss">
                    {previewError}
                </div>
            ) : preview ? (
                <>
                    <div className="rounded-lg border border-line bg-panel p-3 space-y-2">
                        <div className="flex items-center gap-1.5 text-xs font-medium text-ink">
                            <ShieldCheck className="h-3.5 w-3.5 text-profit" />
                            <span>脱敏边界已生效</span>
                        </div>
                        <div className="grid gap-2 text-xs sm:grid-cols-2">
                            <div>
                                <p className="font-medium text-ink-muted">已纳入本次复盘证据：</p>
                                <p className="mt-0.5 text-ink-soft">
                                    {preview.included_fields.join('、') || '无'}
                                </p>
                            </div>
                            <div>
                                <p className="font-medium text-ink-muted">已自动剔除敏感字段：</p>
                                <p className="mt-0.5 text-ink-soft">
                                    {preview.excluded_fields.join('、')}
                                </p>
                            </div>
                        </div>
                        {preview.evidence_refs.length > 0 && (
                            <div className="flex flex-wrap gap-1.5 pt-1">
                                {preview.evidence_refs.map((ref) => (
                                    <span
                                        key={`${ref.kind}-${ref.ref_id}`}
                                        className="rounded-md border border-line bg-panel-subtle px-2 py-0.5 text-[11px] text-ink-muted"
                                    >
                                        {ref.label}
                                    </span>
                                ))}
                            </div>
                        )}
                    </div>

                    <div className="space-y-1.5">
                        <div className="flex flex-wrap items-center justify-between gap-2">
                            <label
                                htmlFor={`cross-review-prompt-${positionPublicId ?? checkPublicId ?? 'default'}`}
                                className="text-xs font-medium text-ink"
                            >
                                即将发送的脱敏文本（可自由增删后再发送或复制）
                            </label>
                            <div className="flex items-center gap-2">
                                <span className="tn-nums text-[11px] text-ink-faint">
                                    {promptText.length} / 8000 字
                                </span>
                                <Button
                                    type="button"
                                    size="sm"
                                    variant="secondary"
                                    onClick={handleCopyPrompt}
                                >
                                    {copiedPrompt ? <Check className="h-3.5 w-3.5" /> : <Copy className="h-3.5 w-3.5" />}
                                    {copiedPrompt ? '已复制' : '复制脱敏提示词'}
                                </Button>
                            </div>
                        </div>
                        <textarea
                            id={`cross-review-prompt-${positionPublicId ?? checkPublicId ?? 'default'}`}
                            value={promptText}
                            onChange={(e) => setPromptText(e.target.value)}
                            maxLength={8000}
                            rows={10}
                            className="w-full rounded-lg border border-line bg-panel p-3 font-mono text-xs leading-5 text-ink focus:border-line-strong focus:outline-none"
                        />
                    </div>

                    <div className="rounded-lg border border-line bg-panel p-3 space-y-3">
                        <div className="flex flex-wrap items-center justify-between gap-2">
                            <span className="text-xs font-semibold text-ink">
                                多模型交叉评审（可选 1–4 个已启用模型并发对比）
                            </span>
                            {profiles !== null && (
                                <Link
                                    href="/settings/services"
                                    className="text-xs text-ink-muted underline-offset-2 hover:text-ink hover:underline"
                                >
                                    管理模型与用量统计
                                </Link>
                            )}
                        </div>

                        {isLoadingProfiles ? (
                            <p className="text-xs text-ink-faint">正在检查可用模型配置…</p>
                        ) : profiles === null ? (
                            <p className="text-xs text-ink-muted">
                                当前运行环境未启用个人模型通道。你可以直接点击上方「复制脱敏提示词」到外部工具完成复盘。
                            </p>
                        ) : enabledProfiles.length === 0 ? (
                            <div className="flex flex-wrap items-center justify-between gap-2 text-xs text-ink-muted">
                                <span>尚未启用任何模型配置，启用 GPT / Gemini 后即可在这里一键交叉复盘。</span>
                                <Button asChild size="sm" variant="secondary">
                                    <Link href="/settings/services">前往服务连接配置</Link>
                                </Button>
                            </div>
                        ) : (
                            <>
                                <div className="flex flex-wrap gap-2">
                                    {enabledProfiles.map((profile) => {
                                        const checked = selectedIds.includes(profile.id)
                                        return (
                                            <label
                                                key={profile.id}
                                                className={`inline-flex cursor-pointer items-center gap-2 rounded-lg border px-3 py-1.5 text-xs transition-colors ${
                                                    checked
                                                        ? 'border-line-strong bg-panel-subtle font-medium text-ink'
                                                        : 'border-line bg-canvas text-ink-muted hover:border-line-strong'
                                                }`}
                                            >
                                                <input
                                                    type="checkbox"
                                                    checked={checked}
                                                    onChange={() => toggleProfile(profile.id)}
                                                    className="h-3.5 w-3.5 rounded border-line"
                                                />
                                                <span>{profile.label}</span>
                                                <span className="font-mono text-[11px] text-ink-faint">
                                                    {profile.model}
                                                </span>
                                                <StatusPill tone="neutral">
                                                    {protocolBadgeLabel(profile.protocol)}
                                                </StatusPill>
                                            </label>
                                        )
                                    })}
                                </div>

                                <div className="flex flex-wrap items-center gap-3">
                                    <Button
                                        type="button"
                                        size="sm"
                                        onClick={handleRunReview}
                                        disabled={isRunning || selectedIds.length === 0 || !promptText.trim()}
                                    >
                                        <Scale className="h-3.5 w-3.5" />
                                        {isRunning
                                            ? '模型并发评审中…'
                                            : selectedIds.length >= 2
                                                ? `一键交叉复盘（${selectedIds.length} 个模型）`
                                                : '发给所选模型复盘'}
                                    </Button>
                                    {selectedIds.length >= 2 && (
                                        <span className="text-xs text-ink-faint">
                                            并发发送同一份脱敏证据，并排对照不同模型的独立观点；本次 Token 消耗将计入用量统计。
                                        </span>
                                    )}
                                </div>
                            </>
                        )}

                        {runError && (
                            <p className="text-xs text-loss">{runError}</p>
                        )}
                    </div>

                    {results.length > 0 && (
                        <div
                            className={`grid gap-4 ${results.length >= 2 ? 'lg:grid-cols-2' : 'grid-cols-1'}`}
                            data-testid="cross-review-results"
                        >
                            {results.map((item) => {
                                const usageLabel = formatUsageSummary(item.usage)
                                return (
                                    <div
                                        key={item.profile_id}
                                        className="flex flex-col rounded-xl border border-line bg-panel p-4"
                                    >
                                        <div className="flex flex-wrap items-center justify-between gap-2 border-b border-line pb-2.5">
                                            <div className="min-w-0">
                                                <div className="flex flex-wrap items-center gap-1.5">
                                                    <span className="text-sm font-semibold text-ink">{item.label}</span>
                                                    <StatusPill tone={item.ok ? 'positive' : 'negative'}>
                                                        {item.ok ? '评审完成' : '调用失败'}
                                                    </StatusPill>
                                                </div>
                                                <p className="mt-0.5 font-mono text-[11px] text-ink-faint">
                                                    {item.model} · {protocolBadgeLabel(item.protocol)}
                                                </p>
                                            </div>
                                            <div className="flex items-center gap-2">
                                                <span className="tn-nums text-[11px] text-ink-faint">
                                                    {(item.duration_ms / 1000).toFixed(1)}s
                                                </span>
                                                {item.ok && item.message && (
                                                    <Button
                                                        type="button"
                                                        size="sm"
                                                        variant="ghost"
                                                        onClick={() => handleCopyResult(item.profile_id, item.message ?? '')}
                                                    >
                                                        {copiedResultId === item.profile_id ? (
                                                            <Check className="h-3.5 w-3.5" />
                                                        ) : (
                                                            <Copy className="h-3.5 w-3.5" />
                                                        )}
                                                    </Button>
                                                )}
                                            </div>
                                        </div>

                                        <div className="mt-3 flex-1 text-sm">
                                            {item.ok && item.message ? (
                                                <ResearchMarkdown content={item.message} />
                                            ) : (
                                                <p className="text-xs text-loss">
                                                    {item.error || '未能获取模型回复'}
                                                </p>
                                            )}
                                        </div>

                                        {usageLabel && (
                                            <div className="mt-3 border-t border-line pt-2 text-[11px] text-ink-faint tn-nums">
                                                实测用量：{usageLabel}
                                            </div>
                                        )}
                                    </div>
                                )
                            })}
                        </div>
                    )}
                </>
            ) : null}
        </div>
    )
}
