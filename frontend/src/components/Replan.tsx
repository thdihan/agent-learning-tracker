import { useQuery } from '@tanstack/react-query'
import { CalendarClock, Check, Scissors } from 'lucide-react'
import { useState } from 'react'
import { api, type ReplanOptions } from '../lib/api'
import { hours, pct } from '../lib/format'
import { useWrite } from '../lib/useWrite'
import { Button, FormError } from './Form'
import { LineBullet } from './LineBullet'

const dateLabel = (iso: string) =>
  new Date(`${iso}T00:00:00Z`).toLocaleDateString(undefined, { month: 'short', day: 'numeric', year: 'numeric', timeZone: 'UTC' })

/**
 * Shown on Progress while a goal is behind its target date: two ways back, side by side. The learner
 * is the approver, so a choice applies at once as one roadmap edit, and Undo on Changes takes it back.
 */
export function Replan({ goalId }: { goalId: number }) {
  const options = useQuery({ queryKey: ['replan', goalId], queryFn: () => api.replanOptions(goalId) })
  const [done, setDone] = useState('')
  const apply = useWrite(
    (body: { target_date?: string; cut_topic_ids?: number[] }) => api.replan(goalId, body),
    (r) => setDone(`Done: ${r.changes.join('; ')}. Undo it on Changes.`),
  )
  const data = options.data
  if (!data?.behind) {
    return done ? (
      <p role="status" className="mb-6 text-body-sm text-ink-subtle">
        {done}
      </p>
    ) : null
  }
  return (
    <section aria-labelledby="replan-heading" className="mb-8 rounded-md border border-hairline bg-surface-1 p-5">
      <h2 id="replan-heading" className="text-heading text-ink">
        Re-plan
      </h2>
      <p className="mt-1 max-w-[68ch] text-body-sm text-ink-muted">
        {data.status === 'past_due' ? 'Your target date has passed.' : "At your pace you won't reach your target date."} Two
        ways back; pick one, or both. Either applies at once and can be undone on Changes.
      </p>
      <div className="mt-5 grid gap-6 md:grid-cols-2 md:gap-8">
        <MoveDate data={data} onApply={(d) => apply.mutate({ target_date: d })} busy={apply.isPending} />
        <CutTopics
          key={data.cut_topics?.topics.map((t) => t.id).join(',')}
          data={data}
          onApply={(ids) => apply.mutate({ cut_topic_ids: ids })}
          busy={apply.isPending}
        />
      </div>
      <FormError error={apply.error ?? options.error} />
      {done && (
        <p role="status" className="mt-3 text-body-sm text-ink-subtle">
          {done}
        </p>
      )}
    </section>
  )
}

function MoveDate({ data, onApply, busy }: { data: ReplanOptions; onApply: (date: string) => void; busy: boolean }) {
  const move = data.move_date
  return (
    <div>
      <h3 className="flex items-center gap-2 text-body font-medium text-ink">
        <CalendarClock size={16} aria-hidden className="text-ink-tertiary" />
        Move the date
      </h3>
      {move?.possible ? (
        <>
          <p className="mt-1.5 text-body-sm text-ink-muted">
            Finish by <span className="font-medium text-ink">{dateLabel(move.new_target)}</span>
            {move.weeks_later > 0 && `, ${move.weeks_later === 1 ? '1 week' : `${move.weeks_later} weeks`} later`}, at{' '}
            {hours(data.hours_per_week)} a week ({data.hours_per_week_from}).
          </p>
          {move.keep_date_hours_per_week != null && data.target_date && (
            <p className="mt-1 text-caption text-ink-subtle">
              Or keep {dateLabel(data.target_date)} with about {hours(move.keep_date_hours_per_week)} a week.
            </p>
          )}
          <Button variant="primary" className="mt-4" disabled={busy} onClick={() => onApply(move.new_target)}>
            Move to {dateLabel(move.new_target)}
          </Button>
        </>
      ) : (
        <p className="mt-1.5 text-body-sm text-ink-subtle">{move?.reason}</p>
      )}
    </div>
  )
}

function CutTopics({ data, onApply, busy }: { data: ReplanOptions; onApply: (ids: number[]) => void; busy: boolean }) {
  const cut = data.cut_topics
  const [keep, setKeep] = useState<Set<number>>(new Set())
  if (!cut) return null
  const picked = cut.topics.filter((t) => !keep.has(t.id))
  const saved = picked.reduce((sum, t) => sum + t.est_hours, 0)
  // Cut topics are all unstarted, so covered hours stay and only the total shrinks.
  const totalBefore = cut.hours_total_after + cut.hours_saved
  const covered = (cut.coverage_before / 100) * totalBefore
  const after = totalBefore - saved > 0 ? Math.round((covered / (totalBefore - saved)) * 1000) / 10 : cut.coverage_before
  const toggle = (id: number) =>
    setKeep((k) => {
      const next = new Set(k)
      if (next.has(id)) next.delete(id)
      else next.add(id)
      return next
    })
  return (
    <div>
      <h3 className="flex items-center gap-2 text-body font-medium text-ink">
        <Scissors size={16} aria-hidden className="text-ink-tertiary" />
        Cut these topics
      </h3>
      {cut.topics.length === 0 ? (
        <p className="mt-1.5 text-body-sm text-ink-subtle">{cut.reason}</p>
      ) : (
        <>
          <p className="mt-1.5 text-body-sm text-ink-muted">
            Topics you haven't started, from the end of the roadmap. Untick any you want to keep.
          </p>
          <ul className="mt-3 space-y-1" aria-label="Topics to cut">
            {cut.topics.map((t) => {
              const on = !keep.has(t.id)
              return (
                <li key={t.id}>
                  <label className="flex cursor-pointer items-center gap-2.5 rounded-sm px-1 py-1 text-body-sm hover:bg-surface-2">
                    <input
                      type="checkbox"
                      checked={on}
                      onChange={() => toggle(t.id)}
                      className="size-4 shrink-0 accent-primary"
                    />
                    <LineBullet index={t.module_index} size="sm" label={t.module} />
                    <span className={`min-w-0 flex-1 truncate ${on ? 'text-ink' : 'text-ink-subtle line-through'}`}>{t.title}</span>
                    <span className="numerals text-caption text-ink-subtle">{hours(t.est_hours)}</span>
                  </label>
                </li>
              )
            })}
          </ul>
          <p className="mt-3 text-caption text-ink-subtle tabular">
            Saves {hours(saved)}. Coverage {pct(cut.coverage_before)} → <span className="text-ink-muted">{pct(after)}</span>.
            History is kept.
            {cut.protected > 0 && ` ${cut.protected} started, focused or prerequisite topics are never suggested.`}
          </p>
          {!cut.fits && cut.reason && <p className="mt-1 text-caption text-warning">{cut.reason}</p>}
          <Button variant="primary" className="mt-4" disabled={busy || picked.length === 0} onClick={() => onApply(picked.map((t) => t.id))}>
            <Check size={14} aria-hidden />
            Cut {picked.length === 1 ? '1 topic' : `${picked.length} topics`}
          </Button>
        </>
      )}
    </div>
  )
}
