import { ChevronRight, ExternalLink } from 'lucide-react'
import { useId, useState } from 'react'
import type { BlockSource, PlanBlock } from '../lib/api'
import { RichText } from './RichText'

function Source({ src }: { src: BlockSource }) {
  const where = [src.section_title, src.ref, src.note].filter(Boolean).join(' · ')
  return (
    <li className="min-w-0">
      {src.url ? (
        <a
          href={src.url}
          target="_blank"
          rel="noreferrer"
          className="inline-flex items-baseline gap-1 text-primary-hover underline underline-offset-2 hover:text-ink"
        >
          {src.title}
          <ExternalLink size={12} aria-hidden className="shrink-0 self-center" />
          <span className="sr-only">(opens in a new tab)</span>
        </a>
      ) : (
        <span className="text-ink-muted">{src.title}</span>
      )}
      {where && <span className="text-ink-subtle"> · {where}</span>}
    </li>
  )
}

/** A block's learning steps and sources: open while it is to do, folded once it is done or skipped. */
export function BlockDetail({ block }: { block: PlanBlock }) {
  const steps = block.steps ?? []
  const sources = block.sources ?? []
  const [open, setOpen] = useState(block.status === 'todo')
  const id = useId()
  if (!steps.length && !sources.length) return null
  const label = [steps.length && `${steps.length} steps`, sources.length && `${sources.length} sources`]
    .filter(Boolean)
    .join(', ')
  return (
    <div className="mt-2">
      <button
        type="button"
        aria-expanded={open}
        aria-controls={id}
        onClick={() => setOpen((o) => !o)}
        className="-ml-1 inline-flex h-7 items-center gap-1 rounded-sm px-1 text-caption text-ink-subtle transition-colors duration-150 hover:bg-surface-1 hover:text-ink"
      >
        <ChevronRight size={13} aria-hidden className={`transition-transform duration-150 ${open ? 'rotate-90' : ''}`} />
        {open ? 'Hide steps' : `Show ${label}`}
      </button>
      {open && (
        <div id={id} className="mt-1 max-w-[68ch] space-y-3 text-body-sm">
          {steps.length > 0 && (
            <ol className="list-decimal space-y-1.5 pl-5 text-ink-muted marker:text-ink-subtle marker:tabular-nums">
              {steps.map((step, i) => (
                <li key={i}>
                  <RichText text={step} />
                </li>
              ))}
            </ol>
          )}
          {sources.length > 0 && (
            <section>
              <h3 className="text-caption font-medium text-ink-subtle">Use</h3>
              <ul className="mt-1 space-y-1">
                {sources.map((src, i) => (
                  <Source key={i} src={src} />
                ))}
              </ul>
            </section>
          )}
        </div>
      )}
    </div>
  )
}
