/**
 * Safe, zero-dependency Markdown AST parser tailored for Finhub research reports.
 * Never executes raw HTML and only allows http/https links.
 */

export type InlineNode =
    | { type: 'text'; value: string }
    | { type: 'strong'; children: InlineNode[] }
    | { type: 'em'; children: InlineNode[] }
    | { type: 'code'; value: string }
    | { type: 'link'; href: string; label: string }

export type TableAlign = 'left' | 'right' | 'center'

export type BlockNode =
    | { type: 'heading'; level: 1 | 2 | 3 | 4; children: InlineNode[] }
    | { type: 'paragraph'; children: InlineNode[] }
    | { type: 'list'; ordered: boolean; items: InlineNode[][] }
    | { type: 'blockquote'; children: InlineNode[] }
    | { type: 'hr' }
    | { type: 'table'; headers: InlineNode[][]; alignments: TableAlign[]; rows: InlineNode[][][] }

function isSafeHttpUrl(raw: string): boolean {
    return /^https?:\/\/[^\s<>"]+$/i.test(raw.trim())
}

export function parseInlineMarkdown(raw: string): InlineNode[] {
    const text = raw.replace(/\*\*([^*\n]+?)([：:])\*\*/g, '**$1**$2')
    const nodes: InlineNode[] = []
    const tokenRegex = /`([^`\n]+)`|\[([^\]\n]+)\]\(([^)\s]+)\)|\*\*([^*\n]+)\*\*|\*([^*\n]+)\*|(https?:\/\/[^\s<>()]+[^\s<>().,;!?，。；！？])/g
    let lastIndex = 0

    for (const match of text.matchAll(tokenRegex)) {
        const index = match.index ?? 0
        if (index > lastIndex) {
            nodes.push({ type: 'text', value: text.slice(lastIndex, index) })
        }
        if (match[1] !== undefined) {
            nodes.push({ type: 'code', value: match[1] })
        } else if (match[2] !== undefined && match[3] !== undefined) {
            if (isSafeHttpUrl(match[3])) {
                nodes.push({ type: 'link', href: match[3].trim(), label: match[2] })
            } else {
                nodes.push({ type: 'text', value: match[2] })
            }
        } else if (match[4] !== undefined) {
            nodes.push({ type: 'strong', children: parseInlineMarkdown(match[4]) })
        } else if (match[5] !== undefined) {
            nodes.push({ type: 'em', children: parseInlineMarkdown(match[5]) })
        } else if (match[6] !== undefined && isSafeHttpUrl(match[6])) {
            nodes.push({ type: 'link', href: match[6], label: match[6] })
        } else {
            nodes.push({ type: 'text', value: match[0] })
        }
        lastIndex = index + match[0].length
    }

    if (lastIndex < text.length) {
        nodes.push({ type: 'text', value: text.slice(lastIndex) })
    }
    return nodes
}

function splitTableRow(line: string): string[] {
    const trimmed = line.trim().replace(/^\|/, '').replace(/\|$/, '')
    return trimmed.split('|').map((cell) => cell.trim())
}

function parseTableSeparator(line: string): TableAlign[] | null {
    const trimmed = line.trim()
    if (!trimmed.includes('|') || !trimmed.includes('-')) return null
    const cells = splitTableRow(trimmed)
    if (cells.length === 0) return null
    const alignments: TableAlign[] = []
    for (const cell of cells) {
        if (!/^:?-{2,}:?$/.test(cell)) return null
        if (cell.startsWith(':') && cell.endsWith(':')) alignments.push('center')
        else if (cell.endsWith(':')) alignments.push('right')
        else alignments.push('left')
    }
    return alignments
}

export function parseResearchMarkdown(source: string): BlockNode[] {
    const cleaned = source.replace(/<!--[\s\S]*?-->/g, '').replace(/\r\n/g, '\n')
    const lines = cleaned.split('\n')
    const blocks: BlockNode[] = []
    let i = 0

    while (i < lines.length) {
        const line = lines[i]
        const trimmed = line.trim()

        if (!trimmed) {
            i += 1
            continue
        }

        if (/^(?:---|\*\*\*|___)\s*$/.test(trimmed)) {
            blocks.push({ type: 'hr' })
            i += 1
            continue
        }

        const headingMatch = trimmed.match(/^(#{1,4})\s+(.+)$/)
        if (headingMatch) {
            const level = headingMatch[1].length as 1 | 2 | 3 | 4
            blocks.push({ type: 'heading', level, children: parseInlineMarkdown(headingMatch[2].trim()) })
            i += 1
            continue
        }

        // GFM pipe table
        if (trimmed.includes('|') && i + 1 < lines.length) {
            const alignments = parseTableSeparator(lines[i + 1])
            if (alignments) {
                const headerCells = splitTableRow(trimmed)
                const headers = headerCells.map((cell) => parseInlineMarkdown(cell))
                const rows: InlineNode[][][] = []
                i += 2
                while (i < lines.length && lines[i].trim() && lines[i].includes('|')) {
                    const rowCells = splitTableRow(lines[i])
                    rows.push(
                        alignments.map((_, colIdx) => parseInlineMarkdown(rowCells[colIdx] ?? '')),
                    )
                    i += 1
                }
                blocks.push({ type: 'table', headers, alignments, rows })
                continue
            }
        }

        if (trimmed.startsWith('>')) {
            const quoteLines: string[] = []
            while (i < lines.length && lines[i].trim().startsWith('>')) {
                quoteLines.push(lines[i].trim().replace(/^>\s?/, ''))
                i += 1
            }
            blocks.push({ type: 'blockquote', children: parseInlineMarkdown(quoteLines.join(' ')) })
            continue
        }

        if (/^[-*]\s+/.test(trimmed)) {
            const items: InlineNode[][] = []
            while (i < lines.length && /^[-*]\s+/.test(lines[i].trim())) {
                items.push(parseInlineMarkdown(lines[i].trim().replace(/^[-*]\s+/, '')))
                i += 1
            }
            blocks.push({ type: 'list', ordered: false, items })
            continue
        }

        if (/^\d+\.\s+/.test(trimmed)) {
            const items: InlineNode[][] = []
            while (i < lines.length && /^\d+\.\s+/.test(lines[i].trim())) {
                items.push(parseInlineMarkdown(lines[i].trim().replace(/^\d+\.\s+/, '')))
                i += 1
            }
            blocks.push({ type: 'list', ordered: true, items })
            continue
        }

        const paragraphLines: string[] = []
        while (
            i < lines.length
            && lines[i].trim()
            && !/^(?:#{1,4}\s+|[-*]\s+|\d+\.\s+|>\s?|(?:---|\*\*\*|___)\s*$)/.test(lines[i].trim())
            && !(lines[i].includes('|') && i + 1 < lines.length && parseTableSeparator(lines[i + 1]))
        ) {
            paragraphLines.push(lines[i].trim())
            i += 1
        }
        if (paragraphLines.length > 0) {
            blocks.push({ type: 'paragraph', children: parseInlineMarkdown(paragraphLines.join(' ')) })
        }
    }

    return blocks
}
