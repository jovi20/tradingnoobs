'use client'

import { useRef, useState, type FormEvent } from 'react'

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
import { Input } from '@/components/ui/Input'
import { decisionsAPI, type ImpulseDetail } from '@/lib/api/decisions'
import { formatDecisionApiError } from '@/lib/adapters/decisions'

interface ImpulseWithdrawDialogProps {
    open: boolean
    onOpenChange: (open: boolean) => void
    impulse: ImpulseDetail
    token: string
    onCompleted: (updated: ImpulseDetail) => void
}

export function ImpulseWithdrawDialog(props: ImpulseWithdrawDialogProps) {
    if (!props.open) return null
    return <ImpulseWithdrawDialogContent {...props} />
}

function ImpulseWithdrawDialogContent({
    open,
    onOpenChange,
    impulse,
    token,
    onCompleted,
}: ImpulseWithdrawDialogProps) {
    // Spec §7.1: 撤回原因必填，无默认文案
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
            setError('撤回冲动记录必须填写撤回原因。')
            return
        }

        const payload = {
            expected_version: impulse.current.version_no,
            reason: trimmedReason,
        }
        const serialized = JSON.stringify(payload)
        if (retryRef.current?.payload !== serialized) {
            retryRef.current = { payload: serialized, key: crypto.randomUUID() }
        }

        setBusy(true)
        try {
            const updated = await decisionsAPI.withdrawImpulse(
                impulse.public_id,
                payload,
                retryRef.current.key,
                token,
            )
            retryRef.current = null
            onCompleted(updated)
            onOpenChange(false)
        } catch (err) {
            setError(formatDecisionApiError(err, '撤回失败，请重试。'))
        } finally {
            setBusy(false)
        }
    }

    return (
        <Dialog open={open} onOpenChange={onOpenChange}>
            <DialogContent size="sm">
                <DialogHeader>
                    <DialogTitle>撤回这条冲动记录</DialogTitle>
                    <DialogDescription>
                        撤回将以只追加版本保存，不会删除历史记录，也不会改动任何交易账务；撤回后不能再复核或修订。
                    </DialogDescription>
                </DialogHeader>

                <form onSubmit={handleSubmit} className="space-y-4" noValidate>
                    <div className="space-y-1.5">
                        <label htmlFor="withdraw-impulse-reason" className="block text-xs font-semibold text-ink-soft">
                            撤回原因 <span className="text-loss">*</span>
                        </label>
                        <Input
                            id="withdraw-impulse-reason"
                            required
                            maxLength={300}
                            value={reason}
                            onChange={(e) => setReason(e.target.value)}
                            placeholder="例如：录错标的 / 重复记录"
                        />
                    </div>

                    {error && (
                        <div role="alert">
                            <Callout kind="error">{error}</Callout>
                        </div>
                    )}

                    <DialogFooter className="flex-wrap">
                        <Button type="button" variant="ghost" disabled={busy} onClick={() => onOpenChange(false)}>
                            取消
                        </Button>
                        <Button type="submit" variant="danger" loading={busy}>
                            确认撤回
                        </Button>
                    </DialogFooter>
                </form>
            </DialogContent>
        </Dialog>
    )
}
