import {useMemo, useSyncExternalStore} from 'react'

const change = 'journal:navigate'
function subscribe(update: () => void) {
    window.addEventListener('popstate', update)
    window.addEventListener(change, update)
    return () => {
        window.removeEventListener('popstate', update)
        window.removeEventListener(change, update)
    }
}

const pathname = () => location.pathname.replace(/\/+$/, '') || '/'
const query = () => location.search
export const usePathname = () => useSyncExternalStore(subscribe, pathname)
export function useSearchParams() {
    const search = useSyncExternalStore(subscribe, query)
    return useMemo(() => new URLSearchParams(search), [search])
}
export function useParams() {
    const path = usePathname()
    return useMemo(() => ({id: path.match(/^\/(?:decisions|positions|research|settings\/accounts)\/([^/]+)/)?.[1]}), [path])
}

export function isProductPage(url: URL) {
    return url.origin === location.origin && !url.hash &&
        /^\/(?:admin|timeline|decisions|research|positions|assets|daily|dashboard|strategies|settings)(?:\/|$)/.test(url.pathname)
}

function navigate(path: string, replace = false) {
    const url = new URL(path, location.href)
    if (!isProductPage(url)) {
        const target = path === '/login' ? '/cdn-cgi/access/logout' : url.href
        if (replace) location.replace(target)
        else location.assign(target)
        return
    }
    if (url.href === location.href) return
    const newPage = url.pathname !== location.pathname
    if (replace) history.replaceState(null, '', url)
    else history.pushState(null, '', url)
    window.dispatchEvent(new Event(change))
    if (newPage) window.scrollTo({top: 0, behavior: 'instant'})
}

const router = {
    push: (path: string) => navigate(path),
    replace: (path: string) => navigate(path, true),
}
export const useRouter = () => router
