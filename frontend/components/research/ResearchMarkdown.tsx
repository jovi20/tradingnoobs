'use client'

import { Fragment } from 'react'

import { cn } from '@/lib/cn'
import {
    parseResearchMarkdown,
    type BlockNode,
    type InlineNode,
    type TableAlign,
} from '@/lib/adapters/research-markdown'

function renderInline(nodes: InlineNode[], keyPrefix: string): React.ReactNode {
    return nodes.map((node, index) => {
        const key = `${keyPrefix}-${index}`
        switch (node.type) {
            case 'text':
                return <Fragment key={key}>{node.value}</Fragment>
            case 'strong':
                return (
                    <strong key={key} className="font-semibold text-ink">
                        {renderInline(node.children, key)}
                    </strong>
                )
            case 'em':
                return (
                    <em key={key} className="italic">
                        {renderInline(node.children, key)}
                    </em>
                )
            case 'code':
                return (
                    <code
                        key={key}
                        className="rounded bg-panel-subtle px-1.5 py-0.5 font-mono text-[0.85em] text-ink"
                    >
                        {node.value}
                    </code>
                )
            case 'link':
                return (
                    <a
                        key={key}
                        href={node.href}
                        target="_blank"
                        rel="noreferrer"
                        className="underline decoration-line-strong underline-offset-4 transition-colors hover:text-ink"
                    >
                        {node.label}
                    </a>
                )
        }
    })
}

function alignClass(align: TableAlign | undefined): string {
    if (align === 'right') return 'text-right tn-nums'
    if (align === 'center') return 'text-center'
    return 'text-left'
}

function renderBlock(block: BlockNode, index: number, hideTopHeading: boolean): React.ReactNode {
    const key = `block-${index}`
    switch (block.type) {
        case 'heading': {
            if (hideTopHeading && index === 0 && block.level === 1) return null
            if (block.level === 1) {
                return (
                    <h2 key={key} className="mt-6 text-xl font-semibold tracking-tight text-ink first:mt-0">
                        {renderInline(block.children, key)}
                    </h2>
                )
            }
            if (block.level === 2) {
                return (
                    <h2 key={key} className="mt-6 border-b border-line pb-1.5 text-base font-semibold tracking-tight text-ink first:mt-0">
                        {renderInline(block.children, key)}
                    </h2>
                )
            }
            if (block.level === 3) {
                return (
                    <h3 key={key} className="mt-5 text-sm font-semibold text-ink first:mt-0">
                        {renderInline(block.children, key)}
                    </h3>
                )
            }
            return (
                <h4 key={key} className="mt-4 text-xs font-semibold uppercase tracking-wide text-ink-muted first:mt-0">
                    {renderInline(block.children, key)}
                </h4>
            )
        }
        case 'paragraph':
            return (
                <p key={key} className="text-sm leading-7 text-ink-soft">
                    {renderInline(block.children, key)}
                </p>
            )
        case 'blockquote':
            return (
                <blockquote key={key} className="border-l-2 border-line-strong bg-panel-subtle/60 px-3.5 py-2.5 text-sm leading-6 text-ink-muted">
                    {renderInline(block.children, key)}
                </blockquote>
            )
        case 'hr':
            return <hr key={key} className="my-4 border-line" />
        case 'list': {
            const ListTag = block.ordered ? 'ol' : 'ul'
            return (
                <ListTag
                    key={key}
                    className={cn(
                        'space-y-1.5 pl-5 text-sm leading-7 text-ink-soft',
                        block.ordered ? 'list-decimal' : 'list-disc',
                    )}
                >
                    {block.items.map((item, itemIdx) => (
                        <li key={`${key}-item-${itemIdx}`} className="pl-0.5">
                            {renderInline(item, `${key}-item-${itemIdx}`)}
                        </li>
                    ))}
                </ListTag>
            )
        }
        case 'table':
            return (
                <div key={key} className="-mx-1 overflow-x-auto rounded-md border border-line bg-canvas/40">
                    <table className="w-full min-w-[420px] border-collapse text-xs">
                        <thead>
                            <tr className="border-b border-line bg-panel-subtle/70">
                                {block.headers.map((cell, colIdx) => (
                                    <th
                                        key={`${key}-h-${colIdx}`}
                                        className={cn(
                                            'whitespace-nowrap px-3 py-2 font-semibold text-ink',
                                            alignClass(block.alignments[colIdx]),
                                        )}
                                    >
                                        {renderInline(cell, `${key}-h-${colIdx}`)}
                                    </th>
                                ))}
                            </tr>
                        </thead>
                        <tbody className="divide-y divide-line">
                            {block.rows.map((row, rowIdx) => (
                                <tr key={`${key}-r-${rowIdx}`} className="hover:bg-panel-subtle/40">
                                    {row.map((cell, colIdx) => (
                                        <td
                                            key={`${key}-r-${rowIdx}-c-${colIdx}`}
                                            className={cn(
                                                'whitespace-nowrap px-3 py-2 text-ink-soft',
                                                alignClass(block.alignments[colIdx]),
                                            )}
                                        >
                                            {renderInline(cell, `${key}-r-${rowIdx}-c-${colIdx}`)}
                                        </td>
                                    ))}
                                </tr>
                            ))}
                        </tbody>
                    </table>
                </div>
            )
    }
}

interface ResearchMarkdownProps {
    content: string
    hideTopHeading?: boolean
    className?: string
}

export function ResearchMarkdown({
    content,
    hideTopHeading = true,
    className,
}: ResearchMarkdownProps) {
    const blocks = parseResearchMarkdown(content)
    return (
        <div className={cn('space-y-3.5', className)}>
            {blocks.map((block, idx) => renderBlock(block, idx, hideTopHeading))}
        </div>
    )
}
