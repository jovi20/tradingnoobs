'use client'

import Link from 'next/link'
import { BookOpen, Layers } from 'lucide-react'

import { cn } from '@/lib/cn'

export type ResearchSectionTab = 'research' | 'strategies'

const TABS: Array<{
    key: ResearchSectionTab
    href: string
    label: string
    icon: typeof BookOpen
}> = [
    { key: 'research', href: '/research', label: '研究报告', icon: BookOpen },
    { key: 'strategies', href: '/strategies', label: '交易策略', icon: Layers },
]

export function ResearchSectionTabs({ active }: { active: ResearchSectionTab }) {
    return (
        <nav
            aria-label="研究与策略切换"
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
                            'inline-flex flex-1 items-center justify-center gap-2 rounded-md px-3.5 py-2 text-sm font-medium transition-colors sm:flex-initial',
                            isActive
                                ? 'bg-panel text-ink shadow-sm dark:shadow-none'
                                : 'text-ink-muted hover:text-ink',
                        )}
                    >
                        <Icon className={cn('h-4 w-4 shrink-0', isActive ? 'text-ink' : 'text-ink-faint')} />
                        <span>{tab.label}</span>
                    </Link>
                )
            })}
        </nav>
    )
}
