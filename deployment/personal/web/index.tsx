import {usePathname, useSearchParams} from './navigation'
import AdminShell from '@/app/(admin)/layout'
import Jobs from '@/app/(admin)/admin/jobs/page'
import {PersonalOps, ServiceLink} from './services'
import {createRoot} from 'react-dom/client'
import {Providers} from '@/components/Providers'
import Product from '@/app/(product)/layout'
import Timeline from '@/app/(product)/timeline/page'
import Decisions from '@/app/(product)/decisions/page'
import NewDecision from '@/app/(product)/decisions/new/page'
import WeeklyDecision from '@/app/(product)/decisions/weekly/page'
import DecisionDetail from '@/app/(product)/decisions/[id]/page'
import Research from '@/app/(product)/research/page'
import ResearchDetail from '@/app/(product)/research/[id]/page'
import Assets from '@/app/(product)/assets/page'
import Positions from '@/app/(product)/positions/page'
import NewPosition from '@/app/(product)/positions/new/page'
import Import from '@/app/(product)/positions/import/page'
import Detail from '@/app/(product)/positions/[id]/page'
import Trade from '@/app/(product)/positions/[id]/add-batch/page'
import Settings from '@/app/(product)/settings/page'
import Account from '@/app/(product)/settings/accounts/[id]/page'
import Daily from '@/app/(product)/daily/page'
import Strategies from '@/app/(product)/strategies/page'
import Dashboard from '@/app/(product)/dashboard/page'

const routes = {
    '/admin/ops': PersonalOps, '/admin/jobs': Jobs,
    '/timeline': Timeline,
    '/decisions': Decisions, '/decisions/new': NewDecision, '/decisions/weekly': WeeklyDecision,
    '/research': Research, '/positions': Positions, '/positions/new': NewPosition,
    '/positions/import': Import, '/settings': Settings, '/assets': Assets,
    '/daily': Daily, '/dashboard': Dashboard, '/strategies': Strategies,
}
function CurrentPage() {
    const path = usePathname()
    const search = useSearchParams()
    const Page = routes[path as keyof typeof routes]
        ?? (/^\/decisions\/[^/]+$/.test(path) ? DecisionDetail
        : /^\/research\/[^/]+$/.test(path) ? ResearchDetail
        : /^\/positions\/[^/]+\/add-batch$/.test(path) ? Trade
        : /^\/positions\/[^/]+$/.test(path) ? Detail
        : /^\/settings\/accounts\/[^/]+$/.test(path) ? Account : Timeline)
    const key = Page === Trade ? path + '?' + search.toString() : path
    if (path.startsWith('/admin/')) return <AdminShell><Page key={key} /></AdminShell>
    return <Product>{Page === Settings && <ServiceLink />}<Page key={key} /></Product>
}

const AUTH_RETRY_DELAYS_MS = [300, 700, 1500]
const TRANSIENT_AUTH_STATUSES = new Set([403, 502, 503, 504])

function readStoredToken(key: string): string | null {
    try {
        return localStorage.getItem(key)
    } catch {
        return null
    }
}

function writeStoredToken(key: string, value: string): void {
    try {
        localStorage.setItem(key, value)
    } catch {
        // Ignore storage errors (e.g. private browsing or disabled storage).
    }
}

function sleep(ms: number): Promise<void> {
    return new Promise(resolve => setTimeout(resolve, ms))
}

async function fetchAuthWithRetry(input: string, init: RequestInit): Promise<Response> {
    let lastError: unknown
    for (let attempt = 0; attempt <= AUTH_RETRY_DELAYS_MS.length; attempt++) {
        try {
            const response = await fetch(input, init)
            if (!TRANSIENT_AUTH_STATUSES.has(response.status) || attempt === AUTH_RETRY_DELAYS_MS.length) {
                return response
            }
        } catch (error) {
            lastError = error
            if (attempt === AUTH_RETRY_DELAYS_MS.length) {
                throw lastError
            }
        }
        await sleep(AUTH_RETRY_DELAYS_MS[attempt])
    }
    throw lastError ?? new Error('Auth request failed')
}

function getSafeReconnectHref(): string {
    const normalizedPath = '/' + (location.pathname || '').replace(/^\/+/, '')
    const candidate = `${normalizedPath}${location.search || ''}${location.hash || ''}`
    try {
        const resolved = new URL(candidate, location.origin)
        if (resolved.origin === location.origin) {
            return `${resolved.pathname}${resolved.search}${resolved.hash}`
        }
    } catch {
        // Fallback to root if location cannot be resolved safely.
    }
    return '/'
}

function renderBootstrapFallback(): void {
    const root = document.getElementById('root')
    if (!root) return
    const container = document.createElement('div')
    container.className = 'min-h-screen flex items-center justify-center bg-canvas px-4 text-sm text-ink'

    const message = document.createElement('p')
    message.append(document.createTextNode('暂时无法连接私人日志。'))

    const reconnectLink = document.createElement('a')
    reconnectLink.setAttribute('href', getSafeReconnectHref())
    reconnectLink.textContent = '重新连接'
    reconnectLink.className = 'underline underline-offset-4'
    reconnectLink.addEventListener('click', (event) => {
        event.preventDefault()
        location.reload()
    })

    const separator = document.createTextNode(' · ')

    const logoutLink = document.createElement('a')
    logoutLink.setAttribute('href', '/cdn-cgi/access/logout')
    logoutLink.textContent = '重新验证邮箱'
    logoutLink.className = 'underline underline-offset-4'

    message.append(reconnectLink, separator, logoutLink)
    container.append(message)
    root.replaceChildren(container)
}

async function start() {
    const path = location.pathname.replace(/\/+$/, '')
    if (!path || path === '/login' || path === '/register') history.replaceState(null,'','/timeline')
    const key = 'tradingnoobs_token'
    let token = readStoredToken(key)
    const session = token
        ? await fetchAuthWithRetry('/api/auth/me', {
            headers: {Authorization: 'Bearer ' + token},
            cache: 'no-store',
        })
        : null
    if (!session || session.status === 401) {
        const res = await fetchAuthWithRetry('/api/auth/access-session', {
            method: 'POST',
            cache: 'no-store',
        })
        if (!res.ok) throw Error('Login failed')
        const data = await res.json()
        if (!data.access_token) throw Error('No session')
        token = data.access_token
        writeStoredToken(key, token)
    } else if (!session.ok) throw Error('Session unavailable')
    let effectiveCapabilities: Record<string, unknown> | undefined
    try {
        const capRes = await fetch('/api/personal/capabilities', {
            headers: {Authorization: 'Bearer ' + token},
            cache: 'no-store',
        })
        if (capRes.ok) {
            const parsed = await capRes.json()
            if (parsed && typeof parsed === 'object' && !Array.isArray(parsed)) {
                effectiveCapabilities = parsed
            }
        }
    } catch {
        // Fail closed to DISABLED_EFFECTIVE_CAPABILITIES when unavailable.
    }
    createRoot(document.getElementById('root')!).render(
        <Providers effectiveCapabilities={effectiveCapabilities}><CurrentPage /></Providers>
    )
}
start().catch(() => {
    renderBootstrapFallback()
})
