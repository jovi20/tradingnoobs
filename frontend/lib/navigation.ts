import {
    DISABLED_EFFECTIVE_CAPABILITIES,
    isEffectiveCapabilityEnabled,
    type EffectiveCapabilities,
    type EffectiveCapabilityId,
} from './effective-capabilities.ts'

export type UserRole = string | null | undefined
export type NavigationSection = 'product' | 'ops' | 'settings'

export interface NavigationItem {
    href: string
    label: string
    icon: 'timeline' | 'decisions' | 'research' | 'assets' | 'dashboard' | 'positions' | 'strategies' | 'daily' | 'insights' | 'settings' | 'adminJobs' | 'adminOps'
    section: NavigationSection
    requiredCapability?: EffectiveCapabilityId
}

const productItems: NavigationItem[] = [
    { href: '/timeline', label: '时间线', icon: 'timeline', section: 'product' },
    { href: '/decisions', label: '决策', icon: 'decisions', section: 'product' },
    { href: '/research', label: '研究', icon: 'research', section: 'product' },
    { href: '/assets', label: '资产', icon: 'assets', section: 'product' },
    { href: '/positions', label: '交易', icon: 'positions', section: 'product' },
    { href: '/daily', label: '日历', icon: 'daily', section: 'product' },
    { href: '/insights', label: '洞察', icon: 'insights', section: 'product', requiredCapability: 'AI_INSIGHTS' },
]

const adminItems: NavigationItem[] = [
    { href: '/admin/ops', label: '运维', icon: 'adminOps', section: 'ops' },
    { href: '/admin/jobs', label: '任务', icon: 'adminJobs', section: 'ops' },
]

const settingsItem: NavigationItem = { href: '/settings', label: '设置', icon: 'settings', section: 'settings' }

export function getVisibleNavigationItems(
    role: UserRole,
    effectiveCapabilities: EffectiveCapabilities = DISABLED_EFFECTIVE_CAPABILITIES,
): NavigationItem[] {
    const visibleProductItems = productItems.filter((item) => (
        !item.requiredCapability
        || isEffectiveCapabilityEnabled(effectiveCapabilities, item.requiredCapability)
    ))

    if (role === 'admin') {
        return [...visibleProductItems, ...adminItems, settingsItem]
    }
    return [...visibleProductItems, settingsItem]
}

export function getMobileBottomNavigationItems(items: NavigationItem[]): NavigationItem[] {
    // Keep 5 focused product tabs on mobile: Decisions replaces Daily here while Daily stays in desktop sidebar, command palette, and /daily direct link.
    return items.filter((item) => item.section === 'product' && item.href !== '/daily')
}

export function isNavigationItemActive(href: string, pathname: string): boolean {
    if (href === '/timeline') return pathname === href
    if (href === '/research') {
        return (
            pathname === '/research'
            || pathname.startsWith('/research/')
            || pathname === '/strategies'
            || pathname.startsWith('/strategies/')
        )
    }
    return pathname === href || pathname.startsWith(`${href}/`)
}
