import { getHolidays } from '../holidays.ts'
import { fetchAPI } from './core.ts'

export interface SymbolValidation {
    valid: boolean
    symbol: string
    asset_type?: string
    price?: number
    name?: string
    provider?: string
    freshness?: string
    degraded?: boolean
    degraded_reason?: string
    source_refs?: string[]
    as_of?: string
    error?: string
    metadata?: any
    candidates?: { symbol: string; reason: string }[]
}

export interface MarketQuoteTrustMeta {
    freshness: string
    degraded: boolean
    degraded_reason?: string
    source_refs: string[]
    as_of?: string
}

export interface MarketQuoteResponse {
    symbol: string
    asset_type?: string
    quote?: Record<string, any>
    provider?: string
    freshness: string
    degraded: boolean
    degraded_reason?: string
    source_refs: string[]
    as_of?: string
    error?: string
    trust: MarketQuoteTrustMeta
}

export interface MarketHoliday {
    date: string
    name: string
    is_trading?: boolean
}

export interface MarketCalendar {
    market: string
    year: number
    month: number
    holidays: MarketHoliday[]
    trading_days: string[]
    non_trading_days: string[]
}

export function buildLocalMarketCalendar(
    market: string,
    year: number,
    month: number,
): MarketCalendar {
    const holidays = getHolidays(market, year, month - 1).map(holiday => ({
        date: holiday.date,
        name: holiday.name,
        is_trading: false,
    }))
    const trading_days: string[] = []
    const date = new Date(year, month - 1, 1)
    const endDate = new Date(year, month, 0)

    while (date <= endDate) {
        const dateStr = [
            date.getFullYear(),
            String(date.getMonth() + 1).padStart(2, '0'),
            String(date.getDate()).padStart(2, '0'),
        ].join('-')
        const day = date.getDay()
        const isWeekend = day === 0 || day === 6
        const isHoliday = holidays.some(holiday => holiday.date === dateStr)

        if (!isWeekend && !isHoliday) {
            trading_days.push(dateStr)
        }
        date.setDate(date.getDate() + 1)
    }

    return {
        market,
        year,
        month,
        holidays,
        trading_days,
        non_trading_days: [],
    }
}

export const marketAPI = {
    validateSymbol: async (token: string, symbol: string, exchange?: string): Promise<SymbolValidation> => {
        const params = new URLSearchParams()
        if (exchange) params.append('exchange', exchange)
        const query = params.toString()
        return fetchAPI(`/api/market/validate/${symbol}${query ? `?${query}` : ''}`, {}, token)
    },

    getQuote: async (token: string, symbol: string, exchange?: string): Promise<MarketQuoteResponse> => {
        const params = new URLSearchParams()
        if (exchange) params.append('exchange', exchange)
        const query = params.toString()
        return fetchAPI(`/api/market/quote/${symbol}${query ? `?${query}` : ''}`, {}, token)
    },

    calendar: async (token: string, market: string, year: number, month: number): Promise<MarketCalendar> => {
        try {
            return await fetchAPI(`/api/market/calendar?market=${market}&year=${year}&month=${month}`, {}, token)
        } catch (err) {
            console.warn(`Failed to fetch calendar for ${market}, using local fallback`, err)
            return buildLocalMarketCalendar(market, year, month)
        }
    },
}
