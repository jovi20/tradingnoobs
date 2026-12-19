'use client'

import { useState } from 'react'
import { useQuery } from '@tanstack/react-query'
import { ChevronDown, ChevronUp } from 'lucide-react'

import { useEffectiveCapabilities } from '@/contexts/EffectiveCapabilitiesContext'
import { isEffectiveCapabilityEnabled } from '@/lib/effective-capabilities'
import { Callout } from '@/components/ui/Callout'
import { StatusPill } from '@/components/ui/StatusPill'
import {
    decisionsAPI,
    type PriceEvaluationKind,
    type PriceEvaluationOut,
} from '@/lib/api/decisions'
import {
    evaluationBasisLabel,
    formatDecisionApiError,
    formatDecisionDateTime,
    formatDecimalString,
    formatPriceEvaluationKind,
    formatPriceEvaluationResult,
    resolvePriceEvidenceWatermark,
} from '@/lib/adapters/decisions'

interface PriceEvidencePanelProps {
    impulseId: string
    currentVersionNo: number
    token: string
    timeZone: string
}

const EVALUATION_KIND_ORDER: ReadonlyArray<PriceEvaluationKind> = [
    'BETTER_PRICE',
    'OUTCOME_7D',
    'OUTCOME_30D',
]

/**
 * Capability-gated panel for DECISION_PRICE_EVIDENCE.
 * When disabled, returns null immediately without mounting any query or requesting
 * `/api/decision-price-evidence/*`.
 */
export function PriceEvidencePanel(props: PriceEvidencePanelProps) {
    const effectiveCapabilities = useEffectiveCapabilities()
    if (!isEffectiveCapabilityEnabled(effectiveCapabilities, 'DECISION_PRICE_EVIDENCE')) {
        return null
    }
    return <PriceEvidencePanelContent {...props} />
}

function PriceEvidencePanelContent({
    impulseId,
    currentVersionNo,
    token,
    timeZone,
}: PriceEvidencePanelProps) {
    const [expandedKey, setExpandedKey] = useState<string | null>(null)

    const query = useQuery({
        queryKey: ['decision-price-evidence', token, impulseId],
        queryFn: () => decisionsAPI.getImpulsePriceEvidence(impulseId, token),
        enabled: !!token && !!impulseId,
    })

    if (query.isPending) {
        return (
            <section className="rounded-lg border border-line bg-panel p-5 shadow-panel dark:shadow-none">
                <h2 className="text-base font-semibold text-ink">系统日线价格证据</h2>
                <p className="mt-2 text-sm text-ink-muted">正在读取已保存的日线判定快照…</p>
            </section>
        )
    }

    if (query.error) {
        return (
            <section className="rounded-lg border border-line bg-panel p-5 shadow-panel dark:shadow-none">
                <h2 className="text-base font-semibold text-ink">系统日线价格证据</h2>
                <div className="mt-3">
                    <Callout kind="warning">
                        暂无法读取系统价格判定：{formatDecisionApiError(query.error)}。手动填价功能不受影响。
                    </Callout>
                </div>
            </section>
        )
    }

    const data = query.data
    if (!data) return null

    const watermark = resolvePriceEvidenceWatermark(data)
    const evaluations: Array<{ kind: PriceEvaluationKind; latest: PriceEvaluationOut; history: PriceEvaluationOut[] }> = []
    for (const kind of EVALUATION_KIND_ORDER) {
        const latest = data.latest?.[kind]
        if (latest) {
            evaluations.push({
                kind,
                latest,
                history: data.history?.[kind] ?? [],
            })
        }
    }

    return (
        <section
            aria-label="系统日线价格证据"
            className="space-y-4 rounded-lg border border-line bg-panel p-5 shadow-panel dark:shadow-none"
        >
            <div className="flex flex-wrap items-start justify-between gap-2">
                <div>
                    <h2 className="text-base font-semibold text-ink">系统日线价格证据</h2>
                    <p className="mt-0.5 text-xs text-ink-muted">
                        仅读取盘后回填写入的判定快照，不发起实时行情请求；涨跌只描述方向，不使用盈亏配色。
                    </p>
                </div>
                <div className="tn-nums text-right text-[11px] text-ink-faint">
                    {watermark.lastSuccessAt ? (
                        <p>最近一次成功抓取：{formatDecisionDateTime(watermark.lastSuccessAt, timeZone)}</p>
                    ) : (
                        <p>尚无抓取成功记录</p>
                    )}
                </div>
            </div>

            {watermark.lastError && (
                <Callout kind="warning" title="最近一次日线抓取异常">
                    <span className="font-mono text-xs">{watermark.lastError}</span>
                    ；系统判定不足时，请使用上方「手动填价」补充记录。
                </Callout>
            )}

            {evaluations.length === 0 ? (
                <p className="rounded-md border border-dashed border-line-strong bg-panel-subtle/50 px-4 py-3 text-xs leading-5 text-ink-muted">
                    尚无系统判定结果。盘后回填任务完成后会写入只追加判定快照；你也可以随时使用手动填价。
                </p>
            ) : (
                <div className="space-y-3">
                    {evaluations.map(({ kind, latest, history }) => {
                        const resultMeta = formatPriceEvaluationResult(latest.result, latest.reason_code)
                        const basisLabel = evaluationBasisLabel(latest, currentVersionNo)
                        const snapshot = latest.evaluation_snapshot ?? {}
                        const isOpen = expandedKey === kind
                        const refPrice = snapshot.reference_price ?? snapshot.P ?? null
                        const refCurrency = snapshot.currency ?? snapshot.u ?? ''
                        const d0 = snapshot.window_start ?? snapshot.d0 ?? null
                        const d1 = snapshot.window_end ?? snapshot.d1 ?? snapshot.target_date ?? null

                        return (
                            <article
                                key={kind}
                                className="space-y-2 rounded-md border border-line bg-canvas p-3.5"
                            >
                                <div className="flex flex-wrap items-center justify-between gap-2">
                                    <div className="space-y-0.5">
                                        <p className="text-sm font-semibold text-ink">
                                            {formatPriceEvaluationKind(kind)}
                                        </p>
                                        <p className="tn-nums text-xs text-ink-muted">
                                            {basisLabel}
                                        </p>
                                    </div>
                                    <StatusPill tone={resultMeta.tone}>{resultMeta.label}</StatusPill>
                                </div>

                                {resultMeta.detail && (
                                    <p className="text-xs text-ink-muted">原因：{resultMeta.detail}</p>
                                )}

                                <div className="tn-nums flex flex-wrap gap-x-4 gap-y-1 text-[11px] text-ink-faint">
                                    {refPrice && (
                                        <span>
                                            参考价：<span className="font-mono text-ink-soft">{formatDecimalString(String(refPrice))} {String(refCurrency)}</span>
                                        </span>
                                    )}
                                    {d0 && d1 ? (
                                        <span>
                                            窗口：<span className="font-mono text-ink-soft">{String(d0)} ~ {String(d1)}</span>
                                        </span>
                                    ) : snapshot.target_date ? (
                                        <span>
                                            目标日：<span className="font-mono text-ink-soft">{String(snapshot.target_date)}</span>
                                        </span>
                                    ) : null}
                                    {snapshot.touched_date && (
                                        <span>
                                            最早触及：<span className="font-mono text-ink-soft">{String(snapshot.touched_date)}</span>
                                            {snapshot.touched_provider ? ` (${String(snapshot.touched_provider)})` : ''}
                                        </span>
                                    )}
                                    <span>算法：<span className="font-mono">{latest.algorithm}</span></span>
                                    <span>判定于：{formatDecisionDateTime(latest.evaluated_at, timeZone)}</span>
                                </div>

                                <button
                                    type="button"
                                    aria-expanded={isOpen}
                                    onClick={() => setExpandedKey(isOpen ? null : kind)}
                                    className="inline-flex items-center gap-1 text-[11px] font-medium text-ink-muted transition-colors hover:text-ink"
                                >
                                    {isOpen ? '收起快照证据' : '查看快照证据与判定历史'}
                                    {isOpen ? <ChevronUp className="h-3.5 w-3.5" /> : <ChevronDown className="h-3.5 w-3.5" />}
                                </button>

                                {isOpen && (
                                    <div className="space-y-2 border-t border-line pt-2.5 text-xs">
                                        {Array.isArray(snapshot.used_bars) && snapshot.used_bars.length > 0 && (
                                            <div className="space-y-1">
                                                <p className="text-[11px] font-semibold text-ink-soft">
                                                    所用日线快照（<span className="tn-nums">{snapshot.used_bars.length}</span> 根）
                                                </p>
                                                <div className="max-h-40 space-y-1 overflow-y-auto">
                                                    {snapshot.used_bars.map((bar) => (
                                                        <div
                                                            key={`${bar.provider}-${bar.trading_date}`}
                                                            className="tn-nums flex flex-wrap items-center justify-between gap-2 rounded bg-panel px-2.5 py-1 font-mono text-[11px] text-ink-muted"
                                                        >
                                                            <span className="text-ink">{bar.trading_date}</span>
                                                            <span>
                                                                L {formatDecimalString(bar.low)} / H {formatDecimalString(bar.high)} / C {formatDecimalString(bar.close)} {bar.currency}
                                                            </span>
                                                            <span className="text-ink-faint">
                                                                {bar.provider} · {bar.adjustment_mode}
                                                            </span>
                                                        </div>
                                                    ))}
                                                </div>
                                            </div>
                                        )}

                                        {history.length > 1 && (
                                            <div className="space-y-1">
                                                <p className="text-[11px] font-semibold text-ink-soft">
                                                    历史判定记录（<span className="tn-nums">{history.length}</span>）
                                                </p>
                                                {history.map((item) => {
                                                    const histMeta = formatPriceEvaluationResult(item.result, item.reason_code)
                                                    return (
                                                        <p key={item.public_id} className="tn-nums text-[11px] text-ink-faint">
                                                            {formatDecisionDateTime(item.evaluated_at, timeZone)} ·{' '}
                                                            {histMeta.label} · 依据第 {item.impulse_version_no} 版
                                                            {item.reason_code ? ` (${item.reason_code})` : ''}
                                                        </p>
                                                    )
                                                })}
                                            </div>
                                        )}
                                    </div>
                                )}
                            </article>
                        )
                    })}
                </div>
            )}
        </section>
    )
}
