'use client'

import { useState } from 'react'
import { useAuth } from '@/contexts/AuthContext'
import {
    accountsAPI,
    type JournalTransactionCreateType,
} from '@/lib/api'
import { journalTimeInput } from '@/lib/journal-time'
import { Loader2, Plus } from 'lucide-react'
import { getCurrencySymbol } from '@/lib/symbolUtils'

interface TransactionFormProps {
    token: string
    accountId: number | string
    currency: string
    timeZone?: string
    onSuccess: () => void
    onCancel?: () => void
}

interface TransactionFormState {
    type: JournalTransactionCreateType
    amount: string
    date: string
    description: string
}

function defaultTransactionDate(timeZone: string): string {
    return journalTimeInput(new Date().toISOString(), timeZone).slice(0, 16)
}

export function TransactionForm({ token, accountId, currency, timeZone, onSuccess, onCancel }: TransactionFormProps) {
    const { user } = useAuth()
    const effectiveTimeZone = timeZone || user?.timezone || 'UTC'
    const [isSubmitting, setIsSubmitting] = useState(false)
    const [error, setError] = useState('')
    const [idempotencyKey, setIdempotencyKey] = useState(() => crypto.randomUUID())
    const [formData, setFormData] = useState<TransactionFormState>(() => ({
        type: 'DEPOSIT',
        amount: '',
        date: defaultTransactionDate(effectiveTimeZone),
        description: '',
    }))

    const handleSubmit = async (e: React.FormEvent) => {
        e.preventDefault()
        setError('')

        const parsedAmount = Number(formData.amount.trim())
        if (!formData.amount.trim() || !Number.isFinite(parsedAmount) || parsedAmount <= 0) {
            setError('金额必须大于 0')
            return
        }
        if (!formData.date.trim()) {
            setError('请选择日期与时间')
            return
        }

        setIsSubmitting(true)
        try {
            await accountsAPI.createTransaction(
                token,
                accountId,
                {
                    type: formData.type,
                    amount: parsedAmount,
                    currency,
                    date: formData.date,
                    description: formData.description.trim(),
                },
                idempotencyKey,
            )
            setFormData((current) => ({
                ...current,
                amount: '',
                date: defaultTransactionDate(effectiveTimeZone),
                description: '',
            }))
            setIdempotencyKey(crypto.randomUUID())
            onSuccess()
        } catch (err) {
            console.error('Failed to create transaction:', err)
            setError(err instanceof Error && err.message.trim() ? err.message : '添加流水失败，请稍后重试')
        } finally {
            setIsSubmitting(false)
        }
    }

    return (
        <form onSubmit={handleSubmit} className="space-y-4">
            <div className="grid grid-cols-2 gap-4">
                <div className="space-y-2">
                    <label htmlFor="transaction-type" className="text-sm font-medium">类型</label>
                    <select
                        id="transaction-type"
                        className="w-full p-2 border rounded-md bg-background"
                        value={formData.type}
                        onChange={e => setFormData({
                            ...formData,
                            type: e.target.value as JournalTransactionCreateType,
                        })}
                    >
                        <option value="DEPOSIT">入金</option>
                        <option value="WITHDRAWAL">出金</option>
                        <option value="INTEREST">利息</option>
                        <option value="FEE">手续费或税费</option>
                    </select>
                </div>

                <div className="space-y-2">
                    <label htmlFor="transaction-amount" className="text-sm font-medium">金额</label>
                    <div className="relative">
                        <input
                            id="transaction-amount"
                            type="number"
                            step="any"
                            min="0.00000001"
                            required
                            placeholder="0.00"
                            className="w-full p-2 border rounded-md bg-background pl-8 tn-nums"
                            value={formData.amount}
                            onChange={e => setFormData({ ...formData, amount: e.target.value })}
                        />
                        <span className="absolute left-3 top-2 text-muted-foreground">{getCurrencySymbol(currency)}</span>
                    </div>
                </div>
            </div>

            <div className="space-y-2">
                <label htmlFor="transaction-date" className="text-sm font-medium">日期与时间</label>
                <input
                    id="transaction-date"
                    type="datetime-local"
                    required
                    className="w-full p-2 border rounded-md bg-background"
                    value={formData.date}
                    onChange={e => setFormData({ ...formData, date: e.target.value })}
                />
            </div>

            <div className="space-y-2">
                <label htmlFor="transaction-description" className="text-sm font-medium">备注（可选）</label>
                <input
                    id="transaction-description"
                    type="text"
                    className="w-full p-2 border rounded-md bg-background"
                    value={formData.description}
                    onChange={e => setFormData({ ...formData, description: e.target.value })}
                    placeholder="例如：每月入金"
                />
            </div>

            {error && (
                <p role="alert" className="rounded-md border border-loss/30 bg-loss/8 px-3 py-2 text-sm text-loss">
                    {error}
                </p>
            )}

            <div className="flex justify-end gap-2 pt-4">
                {onCancel && (
                    <button
                        type="button"
                        onClick={onCancel}
                        className="px-4 py-2 text-sm text-muted-foreground hover:text-foreground"
                    >
                        取消
                    </button>
                )}
                <button
                    type="submit"
                    disabled={isSubmitting}
                    className="flex items-center gap-2 px-4 py-2 bg-primary text-primary-foreground rounded-md hover:bg-primary/90 disabled:opacity-50"
                >
                    {isSubmitting ? <Loader2 className="h-4 w-4 animate-spin" /> : <Plus className="h-4 w-4" />}
                    添加记录
                </button>
            </div>
        </form>
    )
}
