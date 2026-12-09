import type { MasteryLevel } from '../lib/api'
import { MASTERY_LABELS } from '../lib/mastery'

/**
 * A station on the line, filled as far as the learner has got:
 * hollow ring (not started), ring with a dot (introduced), half full (practiced), full (applied).
 * Shape carries the level, so it reads without colour; a word always goes with it.
 */
export function StationMark({ level, color = 'currentColor', size = 14 }: { level: MasteryLevel; color?: string; size?: number }) {
  return (
    <svg width={size} height={size} viewBox="0 0 16 16" aria-hidden="true" className="shrink-0">
      <circle cx="8" cy="8" r="6.25" fill="var(--color-surface-1)" stroke={color} strokeWidth="2.5" />
      {level === 1 && <circle cx="8" cy="8" r="2" fill={color} />}
      {level === 2 && <path d="M8 1.75a6.25 6.25 0 0 1 0 12.5z" fill={color} />}
      {level === 3 && <circle cx="8" cy="8" r="6.25" fill={color} />}
    </svg>
  )
}

/** Kept for callers that only show the level. */
export function MasteryPips({ level }: { level: MasteryLevel }) {
  return <StationMark level={level} color={level === 0 ? 'var(--color-ink-tertiary)' : 'var(--color-ink-muted)'} />
}

/** The level as a chip: grey before the topic is started, green once it is under way. */
export function MasteryChip({ level, color }: { level: MasteryLevel; color?: string }) {
  const started = level > 0
  return (
    <span
      className={`inline-flex h-6 shrink-0 items-center gap-1.5 rounded-full border pr-2.5 pl-1.5 text-caption ${
        started ? 'border-success/50 bg-success/10 font-semibold text-success' : 'border-hairline bg-surface-1 text-ink-subtle'
      }`}
    >
      <StationMark level={level} color={started ? 'var(--color-success)' : (color ?? 'var(--color-ink-tertiary)')} size={13} />
      {MASTERY_LABELS[level]}
    </span>
  )
}
