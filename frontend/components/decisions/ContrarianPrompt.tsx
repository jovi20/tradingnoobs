'use client'

import Link from 'next/link'
import { ArrowLeft, Timer } from 'lucide-react'

import type { ContrarianAnswer } from '@/lib/api/decisions'
import {
    CONTRARIAN_ANSWER_OPTIONS,
    CONTRARIAN_PROMPT_QUESTION,
} from '@/lib/adapters/decisions'

interface ContrarianPromptProps {
    onSelect: (answer: ContrarianAnswer) => void
}

export function ContrarianPrompt({ onSelect }: ContrarianPromptProps) {
    return (
        <section
            aria-labelledby="contrarian-prompt-heading"
            className="mx-auto w-full max-w-md space-y-6 py-2"
        >
            <div className="flex items-center justify-between gap-2">
                <Link
                    href="/decisions"
                    className="inline-flex items-center gap-1.5 text-xs font-medium text-ink-muted transition-colors hover:text-ink"
                >
                    <ArrowLeft className="h-3.5 w-3.5" />
                    返回决策首页
                </Link>
                <span className="inline-flex items-center gap-1.5 rounded-full bg-panel-subtle px-2.5 py-1 text-[11px] font-semibold text-ink-muted">
                    <Timer className="h-3 w-3" />
                    第 1 步 · 逆向一问
                </span>
            </div>

            <div className="rounded-lg border border-line bg-panel p-5 shadow-panel dark:shadow-none sm:p-6">
                <p className="text-xs font-medium text-ink-faint">事前直觉记录（保存后不可修订）</p>
                <h1
                    id="contrarian-prompt-heading"
                    className="tn-display mt-3 text-2xl font-semibold leading-snug tracking-tight text-ink sm:text-[1.75rem]"
                >
                    {CONTRARIAN_PROMPT_QUESTION}
                </h1>
                <p className="mt-2 text-sm leading-6 text-ink-muted">
                    先停十秒回答这个问题。如果答案是否定或拿不准，下一步可以直接选「先等待」，进入 24 小时冷静期。
                </p>

                <div className="mt-6 space-y-3" role="group" aria-label={CONTRARIAN_PROMPT_QUESTION}>
                    {CONTRARIAN_ANSWER_OPTIONS.map((option) => (
                        <button
                            key={option.value}
                            type="button"
                            onClick={() => onSelect(option.value)}
                            className="flex min-h-[52px] w-full flex-col items-start justify-center rounded-md border border-line bg-canvas px-4 py-3 text-left transition-colors hover:border-line-strong hover:bg-panel-subtle focus-visible:outline-none focus-visible:ring-2 focus-visible:ring-ink/40"
                        >
                            <span className="text-base font-semibold text-ink">{option.label}</span>
                            <span className="mt-0.5 text-xs text-ink-muted">{option.hint}</span>
                        </button>
                    ))}
                </div>
            </div>
        </section>
    )
}
