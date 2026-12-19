'use client'

import Link from 'next/link'
import { CalendarCheck2, Compass, Timer } from 'lucide-react'

import { cn } from '@/lib/cn'

export type DecisionsSectionTab = 'home' | 'new' | 'weekly'

const TABS: Array<{
    key: DecisionsSectionTab
    href: string
    label: string
    icon: typeof Compass
}> = [
    { key: 'home', href: '/decisions', label: '决策首页', icon: Compass },
    { key: 'new', href: '/decisions/new', label: '记冲动', icon: Timer },
    { key: 'weekly', href: '/decisions/weekly', label: '本周周检', icon: CalendarCheck2 },
]

export function DecisionsSectionTabs({ active }: { active: DecisionsSectionTab }) {
    return (
        <nav
            aria-label="决策日志视图切换"
            className="inline-flex w-full max-w-full items-center gap-1 rounded-lg border border-line bg-panel-subtle p-1 sm:w-auto"
        >
            {TABS.map((tab) => {
                const Icon = tab.icon
                const isActive = tab.key === active
                return (
                    <Link
                        key={tab.key}
                        href={tab.href}
                        aria-current={isActive ? 'page' : undefined}
                        className={cn(
                            'inline-flex min-w-0 flex-1 items-center justify-center gap-1.5 rounded-md px-2.5 py-2 text-xs font-medium transition-colors sm:flex-initial sm:gap-2 sm:px-3.5 sm:text-sm',
                            isActive
                                ? 'bg-panel text-ink shadow-sm dark:shadow-none'
                                : 'text-ink-muted hover:text-ink',
                        )}
                    >
                        <Icon className={cn('h-4 w-4 shrink-0', isActive ? 'text-ink' : 'text-ink-faint')} />
                        <span className="truncate">{tab.label}</span>
                    </Link>
                )
            })}
        </nav>
    )
}
