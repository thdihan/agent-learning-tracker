import type { GoalSnapshot } from '../lib/api'

const ALL = 'all'

function stateLabel(g: GoalSnapshot) {
  if (g.status === 'draft') return ' (draft)'
  if (g.paused) return ' (paused)'
  return ''
}

/**
 * Switch between roadmaps. Shown once there are two. With `onAll`, it also offers every running
 * roadmap at once (Today's combined day); `selected` null then means that choice.
 */
export function GoalPicker({
  list,
  selected,
  select,
  onAll,
}: {
  list: GoalSnapshot[]
  selected: GoalSnapshot | null
  select: (id: number) => void
  onAll?: () => void
}) {
  if (list.length < 2 || (!selected && !onAll)) return null
  return (
    <label className="flex min-w-[13rem] flex-1 items-center justify-end gap-2 text-body-sm text-ink-subtle md:flex-none">
      <span className="sr-only md:not-sr-only">Roadmap</span>
      <select
        value={selected ? selected.goal_id : ALL}
        onChange={(e) => (e.target.value === ALL ? onAll?.() : select(Number(e.target.value)))}
        className="h-9 w-full min-w-0 rounded-md border border-hairline-strong bg-surface-1 px-2.5 text-ink hover:border-ink-subtle md:w-auto"
      >
        {onAll && <option value={ALL}>All roadmaps</option>}
        {list.map((g) => (
          <option key={g.goal_id} value={g.goal_id}>
            {g.title}
            {stateLabel(g)}
          </option>
        ))}
      </select>
    </label>
  )
}
