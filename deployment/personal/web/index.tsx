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

async function start() {
    const path = location.pathname.replace(/\/+$/, '')
    if (!path || path === '/login' || path === '/register') history.replaceState(null,'','/timeline')
    const key = 'tradingnoobs_token'
    let token = localStorage.getItem(key)
    const session = token && await fetch('/api/auth/me', {headers: {Authorization:'Bearer '+token}, cache:'no-store'})
    if (!session || session.status === 401) {
        const res = await fetch('/api/auth/access-session', {method:'POST', cache:'no-store'})
        if (!res.ok) throw Error('Login failed')
        const data = await res.json()
        if (!data.access_token) throw Error('No session')
        token = data.access_token
        localStorage.setItem(key, token)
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
    document.getElementById('root')!.innerHTML = '暂时无法连接私人日志。<a href="/">重新连接</a> · <a href="/cdn-cgi/access/logout">重新验证邮箱</a>'
})
