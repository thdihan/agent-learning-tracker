import { Plus } from 'lucide-react'
import type { GoalSnapshot } from '../lib/api'
import { pct } from '../lib/format'
import { ProgressBar } from './ProgressBar'

function state(g: GoalSnapshot) {
  if (g.status === 'draft') return 'Draft'
  if (g.paused) return 'Paused'
  return `${pct(g.coverage_pct)} covered`
}

/** Every roadmap side by side: pick one to open it, or start another. */
export function RoadmapShelf({
  list,
  selected,
  select,
  onNew,
}: {
  list: GoalSnapshot[]
  selected: GoalSnapshot | null
  select: (id: number) => void
  onNew?: () => void
}) {
  return (
    <nav aria-label="Your roadmaps" className="-mx-1 overflow-x-auto px-1 pt-5 pb-1">
      <ul className="flex gap-2.5">
        {list.map((g) => {
          const here = g.goal_id === selected?.goal_id
          return (
            <li key={g.goal_id} className="shrink-0">
              <button
                type="button"
                aria-current={here ? 'page' : undefined}
                onClick={() => select(g.goal_id)}
                className={`relative flex w-[13.5rem] flex-col gap-2 overflow-hidden rounded-md border px-3.5 pt-3 pb-3.5 text-left transition-colors duration-150 ${
                  here
                    ? 'border-ink-subtle bg-surface-1'
                    : 'border-hairline bg-surface-1/60 hover:border-hairline-strong hover:bg-surface-1'
                }`}
              >
                {/* Signal yellow marks where you are. */}
                {here && <span aria-hidden className="absolute inset-x-0 top-0 h-1 bg-signal" />}
                <span className="wrap-anywhere text-body-sm font-semibold text-ink">{g.title}</span>
                <span className={`text-caption ${g.paused || g.status === 'draft' ? 'font-semibold text-ink-muted' : 'text-ink-subtle'}`}>
                  {state(g)}
                </span>
                <ProgressBar
                  value={g.status === 'active' ? g.coverage_pct : 0}
                  label={`${g.title} coverage`}
                  size="sm"
                />
              </button>
            </li>
          )
        })}
        {onNew && (
          <li className="shrink-0">
            <button
              type="button"
              onClick={onNew}
              className="flex h-full min-h-[5.25rem] w-[10rem] items-center justify-center gap-1.5 rounded-md border border-dashed border-hairline-strong text-body-sm font-medium text-ink-muted transition-colors duration-150 hover:border-ink-subtle hover:text-ink"
            >
              <Plus size={15} aria-hidden /> New roadmap
            </button>
          </li>
        )}
      </ul>
    </nav>
  )
}
