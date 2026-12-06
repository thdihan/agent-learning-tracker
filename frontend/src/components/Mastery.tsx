import type { MasteryLevel } from '../lib/api'

const LABELS = ['Not started', 'Introduced', 'Practiced', 'Applied'] as const
const FILL = ['bg-mastery-0', 'bg-mastery-1', 'bg-mastery-2', 'bg-mastery-3'] as const

/** Three pips filled up to the level: readable without colour. */
export function MasteryPips({ level }: { level: MasteryLevel }) {
  return (
    <span className="inline-flex items-end gap-[2px]" aria-hidden="true">
      {[1, 2, 3].map((step) => (
        <span
          key={step}
          className={`w-[3px] rounded-[1px] ${step <= level ? FILL[level] : 'bg-hairline-strong'}`}
          style={{ height: 4 + step * 3 }}
        />
      ))}
    </span>
  )
}

export function MasteryChip({ level }: { level: MasteryLevel }) {
  return (
    <span
      className={`inline-flex h-5 shrink-0 items-center gap-1.5 rounded-xs px-1.5 text-caption ${
        level === 0 ? 'text-ink-subtle' : 'text-ink-muted'
      }`}
    >
      <MasteryPips level={level} />
      {LABELS[level]}
    </span>
  )
}
