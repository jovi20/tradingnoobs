export function journalTimeInput(iso: string, timeZone: string): string {
    const parts = new Intl.DateTimeFormat('en-CA', {
        timeZone, year: 'numeric', month: '2-digit', day: '2-digit',
        hour: '2-digit', minute: '2-digit', second: '2-digit', hourCycle: 'h23',
    }).formatToParts(new Date(iso))
    const value = (type: string) => parts.find(part => part.type === type)?.value
    return `${value('year')}-${value('month')}-${value('day')}T${value('hour')}:${value('minute')}:${value('second')}`
}

// An edited minute is already in the profile timezone. Parsing it with Date
// would apply the device timezone and silently normalize DST gaps.
export function tradeTimeMinute(value: string, timeZone: string): string {
    if (/^\d{4}-\d{2}-\d{2}T\d{2}:\d{2}$/.test(value)) return value
    return journalTimeInput(value, timeZone).slice(0, 16)
}
