import { BookOpen, FileText, Globe, PlayCircle, Type } from 'lucide-react'
import type { ReactNode } from 'react'
import type { ResourceKind, ResourceSummary, TopicSource } from '../lib/api'

const ICON = { web: Globe, pdf: FileText, epub: BookOpen, video: PlayCircle, text: Type } as const
const KIND = { web: 'Web page', pdf: 'PDF', epub: 'EPUB', video: 'Video', text: 'Text' } as const

function isLink(location: string) {
  return location.startsWith('http://') || location.startsWith('https://')
}

export function KindIcon({ kind }: { kind: ResourceKind }) {
  const Icon = ICON[kind] ?? FileText
  return <Icon size={14} strokeWidth={1.75} className="shrink-0 text-ink-tertiary" aria-hidden />
}

/** Where to study a topic: "Kubernetes Basics › Pods (p. 12) · whole chapter". */
export function TopicSources({ sources }: { sources: TopicSource[] }) {
  if (!sources.length) return null
  return (
    <ul className="mt-0.5 flex flex-col gap-0.5" aria-label="Sources">
      {sources.map((src, i) => {
        const label = [src.title, src.section_title].filter(Boolean).join(' › ')
        const detail = [src.ref, src.note].filter(Boolean).join(' · ')
        const content = (
          <>
            <KindIcon kind={src.kind} />
            <span className="min-w-0 wrap-anywhere">
              {label}
              {detail && <span className="text-ink-subtle"> · {detail}</span>}
            </span>
          </>
        )
        return (
          <li key={`${src.resource_id}-${src.section ?? 'all'}-${i}`} className="flex min-w-0 items-start gap-1.5 text-caption text-ink-subtle">
            {isLink(src.location) ? (
              <a href={src.location} target="_blank" rel="noreferrer" className="flex min-w-0 items-start gap-1.5 hover:text-ink-muted hover:underline">
                {content}
              </a>
            ) : (
              content
            )}
          </li>
        )
      })}
    </ul>
  )
}

export function ResourceList({
  resources,
  action,
  children,
}: {
  resources: ResourceSummary[]
  /** A control per resource, such as unlinking it. */
  action?: (r: ResourceSummary) => ReactNode
  /** Below the list: adding a resource. */
  children?: ReactNode
}) {
  return (
    <section aria-labelledby="sources-title" className="pt-10">
      <h2 id="sources-title" className="text-heading text-ink">
        Sources
      </h2>
      <p className="mt-1 text-body-sm text-ink-subtle">
        {resources.length ? 'What this roadmap is built from: yours and what your agent read.' : 'Nothing linked to this goal yet.'}
      </p>
      {resources.length > 0 && (
      <ul className="mt-3 border-t border-hairline">
        {resources.map((r) => (
          <li key={r.id} className="grid grid-cols-[16px_1fr_auto_auto] items-center gap-3 border-b border-hairline py-2.5">
            <KindIcon kind={r.kind} />
            <span className="min-w-0 wrap-anywhere text-body text-ink-muted">
              {isLink(r.location) ? (
                <a href={r.location} target="_blank" rel="noreferrer" className="hover:text-ink hover:underline">
                  {r.title}
                </a>
              ) : (
                r.title
              )}
            </span>
            <span className="text-body-sm text-ink-subtle tabular">
              {KIND[r.kind]} · {r.words.toLocaleString()} words
            </span>
            <span>{action?.(r)}</span>
          </li>
        ))}
      </ul>
      )}
      {children}
    </section>
  )
}
