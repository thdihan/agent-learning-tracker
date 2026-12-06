import { Fragment, type ReactNode } from 'react'
import type { TopicNode } from '../lib/api'

/** Inline `code`, **bold** and *emphasis*; everything else stays plain text. */
function inline(text: string): ReactNode[] {
  const parts = text.split(/(`[^`]+`|\*\*[^*]+\*\*|\*[^*]+\*)/g)
  return parts.map((part, i) => {
    if (part.startsWith('`') && part.endsWith('`') && part.length > 2)
      return (
        <code key={i} className="rounded-xs bg-surface-2 px-1 py-px font-mono text-[0.92em] text-ink-muted">
          {part.slice(1, -1)}
        </code>
      )
    if (part.startsWith('**') && part.endsWith('**') && part.length > 4)
      return (
        <strong key={i} className="font-semibold text-ink-muted">
          {part.slice(2, -2)}
        </strong>
      )
    if (part.startsWith('*') && part.endsWith('*') && part.length > 2) return <em key={i}>{part.slice(1, -1)}</em>
    return <Fragment key={i}>{part}</Fragment>
  })
}

/**
 * The small Markdown agents write in a topic's approach or a module's guide: paragraphs,
 * numbered and bulleted lists, inline code. Rendered as text, never as HTML.
 */
export function LightMarkdown({ text, className = '' }: { text: string; className?: string }) {
  const blocks: ReactNode[] = []
  let list: { ordered: boolean; items: string[] } | null = null
  let para: string[] = []
  const flushPara = () => {
    if (para.length) blocks.push(<p key={blocks.length}>{inline(para.join(' '))}</p>)
    para = []
  }
  const flushList = () => {
    if (!list) return
    const items = list.items.map((it, i) => <li key={i}>{inline(it)}</li>)
    blocks.push(
      list.ordered ? (
        <ol key={blocks.length} className="list-decimal space-y-1 pl-5 marker:text-ink-subtle">
          {items}
        </ol>
      ) : (
        <ul key={blocks.length} className="list-disc space-y-1 pl-5 marker:text-ink-subtle">
          {items}
        </ul>
      ),
    )
    list = null
  }
  for (const raw of text.split('\n')) {
    const line = raw.trim()
    const ordered = /^\d+[.)]\s+(.*)$/.exec(line)
    const bullet = /^[-*•]\s+(.*)$/.exec(line)
    if (ordered || bullet) {
      flushPara()
      const isOrdered = ordered != null
      if (list && list.ordered !== isOrdered) flushList()
      list ??= { ordered: isOrdered, items: [] }
      list.items.push((ordered ?? bullet)![1])
    } else if (!line) {
      flushPara()
      flushList()
    } else {
      flushList()
      para.push(line.replace(/^#+\s+/, ''))
    }
  }
  flushPara()
  flushList()
  return <div className={`space-y-2 ${className}`}>{blocks}</div>
}

/** What to understand, what you can do when done, and how to get there. */
export function TopicDetail({ topic, id }: { topic: TopicNode; id: string }) {
  const concepts = topic.concepts ?? []
  const outcomes = topic.outcomes ?? []
  return (
    <div id={id} className="mt-1 mb-3 max-w-[68ch] space-y-4 rounded-md border border-hairline bg-surface-1 p-4 text-body-sm">
      {topic.description && <p className="text-body text-ink-muted">{topic.description}</p>}
      {concepts.length > 0 && (
        <section>
          <h3 className="text-caption font-medium text-ink-subtle">Concepts to understand</h3>
          <ul className="mt-2 flex flex-wrap gap-1.5" aria-label="Concepts to understand">
            {concepts.map((c) => (
              <li key={c} className="rounded-sm border border-hairline bg-surface-2 px-2 py-0.5 text-ink-muted">
                {inline(c)}
              </li>
            ))}
          </ul>
        </section>
      )}
      {outcomes.length > 0 && (
        <section>
          <h3 className="text-caption font-medium text-ink-subtle">When you're done, you can</h3>
          <ul className="mt-2 list-disc space-y-1 pl-5 text-ink-muted marker:text-ink-subtle">
            {outcomes.map((o) => (
              <li key={o}>{inline(o)}</li>
            ))}
          </ul>
        </section>
      )}
      {topic.approach && (
        <section>
          <h3 className="text-caption font-medium text-ink-subtle">How to proceed</h3>
          <LightMarkdown text={topic.approach} className="mt-2 text-ink-muted" />
        </section>
      )}
    </div>
  )
}
