import { Loader2 } from 'lucide-react'

import type { LifecycleNarrativeDraft } from '@/lib/adapters/lifecycle'
import {
    Dialog, DialogContent, DialogDescription, DialogFooter, DialogHeader, DialogTitle,
} from '@/components/ui/Dialog'
import { Button } from '@/components/ui/Button'

interface LifecycleModalsProps {
    editingTruthNarrative: boolean
    isSavingTruthNarrative: boolean
    truthNarrativeForm: LifecycleNarrativeDraft
    onChangeTruthNarrativeForm: (form: LifecycleNarrativeDraft) => void
    onCloseTruthNarrative: () => void
    onSaveTruthNarrative: () => void
}

export function LifecycleModals(props: LifecycleModalsProps) {
    const draft = props.truthNarrativeForm
    const update = (fields: Partial<LifecycleNarrativeDraft>) => {
        props.onChangeTruthNarrativeForm({ ...draft, ...fields })
    }

    return (
        <Dialog
            open={props.editingTruthNarrative}
            onOpenChange={(open) => {
                if (!open && !props.isSavingTruthNarrative) props.onCloseTruthNarrative()
            }}
        >
            <DialogContent size="lg" className="max-h-[85dvh] overflow-y-auto" style={{ animation: 'none' }} hideClose={props.isSavingTruthNarrative}>
                <DialogHeader className="pr-6">
                    <DialogTitle>补充交易理由</DialogTitle>
                    <DialogDescription>
                        先回答三个问题，可以留空。保存只更新理由和计划，不会修改成交价、数量或盈亏。
                    </DialogDescription>
                </DialogHeader>
                <form onSubmit={(event) => { event.preventDefault(); props.onSaveTruthNarrative() }}>
                    <fieldset disabled={props.isSavingTruthNarrative} className="space-y-4">
                        <div>
                            <label htmlFor="narrative-reason" className="mb-1 block text-sm font-medium">为什么做这笔操作？</label>
                            <textarea
                                id="narrative-reason"
                                value={draft.reason}
                                onChange={(event) => update({ reason: event.target.value })}
                                className="input min-h-[80px]"
                                placeholder="记下当时看到的机会或做出调整的原因"
                            />
                        </div>
                        <div>
                            <label htmlFor="narrative-invalidation" className="mb-1 block text-sm font-medium">什么情况说明判断错了？</label>
                            <textarea
                                id="narrative-invalidation"
                                value={draft.invalidationRule}
                                onChange={(event) => update({ invalidationRule: event.target.value })}
                                className="input min-h-[72px]"
                                placeholder="写下会让你重新考虑这笔交易的条件"
                            />
                        </div>
                        <div>
                            <label htmlFor="narrative-exit" className="mb-1 block text-sm font-medium">接下来准备怎么做？</label>
                            <textarea
                                id="narrative-exit"
                                value={draft.plannedExitRule}
                                onChange={(event) => update({ plannedExitRule: event.target.value })}
                                className="input min-h-[72px]"
                                placeholder="继续持有、调整仓位或退出的计划"
                            />
                        </div>
                        <details className="rounded-md border border-line bg-panel-subtle p-4">
                            <summary className="cursor-pointer rounded-sm text-sm font-medium text-ink focus-visible:outline-none focus-visible:ring-2 focus-visible:ring-ink/40">
                                更多细节（可选）
                            </summary>
                            <p className="mt-2 text-xs text-ink-muted">已有内容会随本次保存保留，可以展开查看和修改。</p>
                            <div className="mt-4 space-y-4">
                                <div>
                                    <label htmlFor="narrative-thesis" className="mb-1 block text-sm font-medium">交易假设</label>
                                    <textarea id="narrative-thesis" value={draft.thesis} onChange={(event) => update({ thesis: event.target.value })} className="input min-h-[80px]" />
                                </div>
                                <div>
                                    <label htmlFor="narrative-sizing" className="mb-1 block text-sm font-medium">仓位依据</label>
                                    <textarea id="narrative-sizing" value={draft.sizingRationale} onChange={(event) => update({ sizingRationale: event.target.value })} className="input min-h-[80px]" />
                                </div>
                                <div className="grid gap-4 sm:grid-cols-2">
                                    <div>
                                        <label htmlFor="narrative-emotion" className="mb-1 block text-sm font-medium">交易情绪</label>
                                        <input id="narrative-emotion" value={draft.emotion} onChange={(event) => update({ emotion: event.target.value })} className="input" placeholder="例如：专注、冷静" />
                                    </div>
                                    <div>
                                        <label htmlFor="narrative-confidence" className="mb-1 block text-sm font-medium">信心度</label>
                                        <select
                                            id="narrative-confidence"
                                            value={draft.confidence ?? ''}
                                            onChange={(event) => update({ confidence: event.target.value ? Number(event.target.value) : undefined })}
                                            className="input"
                                        >
                                            <option value="" disabled>未填写</option>
                                            <option value="1">1 · 很低</option>
                                            <option value="2">2 · 较低</option>
                                            <option value="3">3 · 一般</option>
                                            <option value="4">4 · 较高</option>
                                            <option value="5">5 · 很高</option>
                                        </select>
                                    </div>
                                </div>
                                <div>
                                    <label htmlFor="narrative-note" className="mb-1 block text-sm font-medium">补充备注</label>
                                    <textarea id="narrative-note" value={draft.note} onChange={(event) => update({ note: event.target.value })} className="input min-h-[72px]" />
                                </div>
                            </div>
                        </details>
                    </fieldset>
                    <DialogFooter>
                        <Button type="button" variant="secondary" onClick={props.onCloseTruthNarrative} disabled={props.isSavingTruthNarrative}>取消</Button>
                        <Button type="submit" disabled={props.isSavingTruthNarrative}>
                            {props.isSavingTruthNarrative && <Loader2 className="h-4 w-4 animate-spin" />}
                            保存理由
                        </Button>
                    </DialogFooter>
                </form>
            </DialogContent>
        </Dialog>
    )
}
