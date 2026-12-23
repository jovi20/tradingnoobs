export function journalTimeInput(iso: string, timeZone: string): string {
    const parts = new Intl.DateTimeFormat('en-CA', {
        timeZone, year: 'numeric', month: '2-digit', day: '2-digit',
        hour: '2-digit', minute: '2-digit', second: '2-digit', hourCycle: 'h23',
    }).formatToParts(new Date(iso))
    const value = (type: string) => parts.find(part => part.type === type)?.value
    const rawHour = value('hour')
    const hour = rawHour === '24' ? '00' : rawHour
    return `${value('year')}-${value('month')}-${value('day')}T${hour}:${value('minute')}:${value('second')}`
}

// An edited minute is already in the profile timezone. Parsing it with Date
// would apply the device timezone and silently normalize DST gaps.
export function tradeTimeMinute(value: string, timeZone: string): string {
    const localMatch = /^(\d{4}-\d{2}-\d{2}T\d{2}:\d{2})(?::\d{2})?$/.exec(value)
    if (localMatch) return localMatch[1]
    return journalTimeInput(value, timeZone).slice(0, 16)
}

export function normalizePickerLocalMinute(day: string, time: string): string | null {
    const trimmedDay = day.trim()
    if (!/^\d{4}-\d{2}-\d{2}$/.test(trimmedDay)) return null
    const timeMatch = /^([01]\d|2[0-3]):([0-5]\d)(?::[0-5]\d(?:\.\d+)?)?$/.exec(time.trim())
    if (!timeMatch) return null
    return `${trimmedDay}T${timeMatch[1]}:${timeMatch[2]}`
}
