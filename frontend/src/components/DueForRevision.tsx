import { useQuery } from '@tanstack/react-query'
import { useState } from 'react'
import { Link } from 'react-router-dom'
import { api, type Recall, type RevisionRow } from '../lib/api'
import { lineColor } from '../lib/lines'
import { MASTERY_LABELS } from '../lib/mastery'
import { useWrite } from '../lib/useWrite'
import { Button, FormError } from './Form'
import { StationMark } from './Mastery'
import { RecallButtons } from './Recall'

const SHOWN = 5

function when(r: RevisionRow): string {
  if (r.overdue_days === 0) return 'due today'
  return r.overdue_days === 1 ? 'due yesterday' : `due ${r.overdue_days} days ago`
}

const dayName = (iso: string) =>
  new Date(`${iso}T00:00:00Z`).toLocaleDateString(undefined, { weekday: 'short', month: 'short', day: 'numeric', timeZone: 'UTC' })

/**
 * Topics due for spaced revision, across running roadmaps (or one). The learner says how well they
 * remembered each one; that sets when it comes back. Nothing shows when nothing is due this week.
 */
export function DueForRevision({ goalId, showGoal }: { goalId?: number; showGoal: boolean }) {
  const queue = useQuery({ queryKey: ['revisions', goalId], queryFn: () => api.revisions(goalId) })
  const [all, setAll] = useState(false)
  if (!queue.data) return null
  const { due, upcoming } = queue.data
  if (!due.length && !upcoming.length) return null
  const shown = all ? due : due.slice(0, SHOWN)

  return (
    <section aria-labelledby="revision-heading" className="mt-10">
      <h2 id="revision-heading" className="text-heading text-ink">
        Due for revision{due.length > 0 && <span className="ml-2 numerals text-ink-subtle">{due.length}</span>}
      </h2>
      <p className="mt-1 max-w-[62ch] text-body-sm text-ink-subtle">
        Topics you learned come back after 1, 3, 7, 21 and 60 days. Go over one from memory first, then say how it went.
      </p>
      {due.length > 0 && (
        <ul className="mt-3 divide-y divide-hairline border-y border-hairline">
          {shown.map((r) => (
            <DueRow key={r.topic_id} row={r} showGoal={showGoal} />
          ))}
        </ul>
      )}
      {due.length > SHOWN && (
        <Button variant="quiet" className="mt-1" onClick={() => setAll((x) => !x)}>
          {all ? 'Show fewer' : `Show all ${due.length}`}
        </Button>
      )}
      {upcoming.length > 0 && (
        <p className="mt-3 text-body-sm text-ink-subtle">
          Next: {upcoming[0].title} on {dayName(upcoming[0].due)}
          {upcoming.length > 1 && `, and ${upcoming.length - 1} more this week`}.
        </p>
      )}
    </section>
  )
}

function DueRow({ row: r, showGoal }: { row: RevisionRow; showGoal: boolean }) {
  const save = useWrite((recall: Recall) => api.recordRevision(r.topic_id, recall))
  return (
    <li className="flex flex-col gap-2 py-3 md:flex-row md:items-center md:justify-between">
      <div className="min-w-0">
        <p className="flex items-center gap-2 text-body text-ink">
          <StationMark level={r.level} color={lineColor(r.module_index)} />
          <span className="min-w-0">{r.title}</span>
        </p>
        <p className="mt-0.5 pl-[22px] text-caption text-ink-subtle">
          {MASTERY_LABELS[r.level]} · {when(r)} · step {r.step} of {r.steps}
          {showGoal && ` · ${r.goal_title}`}
        </p>
        <FormError error={save.error} />
      </div>
      <div className="flex flex-wrap items-center gap-2 pl-[22px] md:pl-0">
        {r.has_quiz && (
          <Link
            to={`/notes?topic=${r.topic_id}&quiz=take#quizzes`}
            className="inline-flex h-8 items-center rounded-full border border-hairline-strong bg-surface-1 px-3 text-body-sm font-medium text-ink-muted transition-colors duration-150 hover:border-primary hover:text-ink"
          >
            Take quiz
          </Link>
        )}
        <RecallButtons label={`How well you remembered ${r.title}`} disabled={save.isPending} onPick={(x) => save.mutate(x)} />
      </div>
    </li>
  )
}
