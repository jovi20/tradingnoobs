'use client'

import { useState } from 'react'
import { Download } from 'lucide-react'

import { Button } from '@/components/ui/Button'
import { decisionsAPI } from '@/lib/api/decisions'
import { formatDecisionApiError } from '@/lib/adapters/decisions'

interface DecisionExportButtonProps {
    token: string | null
    onError?: (message: string) => void
    onSuccess?: (message: string) => void
    label?: string
}

export function DecisionExportButton({
    token,
    onError,
    onSuccess,
    label = '导出决策记录',
}: DecisionExportButtonProps) {
    const [exporting, setExporting] = useState(false)

    async function handleExport() {
        if (!token || exporting) return
        setExporting(true)
        onError?.('')
        try {
            const payload = await decisionsAPI.exportDecisions(token)
            const blob = new Blob([JSON.stringify(payload, null, 2)], { type: 'application/json' })
            const url = URL.createObjectURL(blob)
            const anchor = document.createElement('a')
            anchor.href = url
            anchor.download = `decision-journal-${new Date().toISOString().slice(0, 10)}.json`
            anchor.click()
            setTimeout(() => URL.revokeObjectURL(url), 1000)
            onSuccess?.(`已导出 ${payload.format}（sha256: ${payload.sha256.slice(0, 12)}…）`)
        } catch (err) {
            onError?.(formatDecisionApiError(err, '导出决策记录失败，请重试。'))
        } finally {
            setExporting(false)
        }
    }

    return (
        <Button
            type="button"
            variant="secondary"
            size="sm"
            loading={exporting}
            disabled={!token}
            onClick={handleExport}
        >
            <Download className="h-3.5 w-3.5" />
            {label}
        </Button>
    )
}
