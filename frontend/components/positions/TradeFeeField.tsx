interface TradeFeeFieldProps {
    value: string
    onChange: (value: string) => void
}

export function TradeFeeField({ value, onChange }: TradeFeeFieldProps) {
    return (
        <div>
            <label htmlFor="trade-fee" className="mb-2 block text-sm font-medium">本笔手续费（USD，选填）</label>
            <input
                id="trade-fee"
                aria-describedby="trade-fee-hint"
                inputMode="decimal"
                className="input tn-nums"
                placeholder="仅填另收的费用合计"
                value={value}
                onChange={event => onChange(event.target.value)}
            />
            <p id="trade-fee-hint" className="mt-1 text-xs text-ink-muted">
                价格已含手续费时请留空，避免重复扣费。
            </p>
        </div>
    )
}
