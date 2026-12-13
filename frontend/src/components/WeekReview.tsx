import { useQuery } from '@tanstack/react-query'
import { ChevronLeft, ChevronRight, CircleAlert } from 'lucide-react'
import { useState } from 'react'
import { Link } from 'react-router-dom'
import { api, type MasteryLevel, type ReviewFields, type ReviewNextAction, type WeeklyReview } from '../lib/api'
import { hours, pct, signedPct } from '../lib/format'
import { lineColor } from '../lib/lines'
import { MASTERY_LABELS } from '../lib/mastery'
import { useWrite } from '../lib/useWrite'
import { Button, FormError, IconButton, ListEditor, TextArea, Warnings } from './Form'
import { StationMark } from './Mastery'
import { RichText } from './RichText'
import { ErrorState, SkeletonRows } from './States'

const DAY = 86400000

function addDays(iso: string, days: number): string {
  return new Date(Date.parse(`${iso}T00:00:00Z`) + days * DAY).toISOString().slice(0, 10)
}

const weekLabel = (start: string, end: string) => {
  const f = (iso: string, year = false) =>
    new Date(`${iso}T00:00:00Z`).toLocaleDateString(undefined, {
      month: 'short',
      day: 'numeric',
      ...(year ? { year: 'numeric' } : {}),
      timeZone: 'UTC',
    })
  return `${f(start)} – ${f(end, true)}`
}

const plural = (n: number, one: string, many = `${one}s`) => `${n} ${n === 1 ? one : many}`

/** "+1.5 h vs last review" style, only when there is a previous review. */
function versus(diff: number | undefined, unit: (n: number) => string): string | null {
  if (diff == null) return null
  if (diff === 0) return 'same as last review'
  return `${diff > 0 ? '+' : '−'}${unit(Math.abs(diff))} vs last review`
}

/**
 * The goal's weekly review: what moved (dated, non-voided evidence only), what is stuck, what
 * waits for a decision, and the written part (summary, next actions, the learner's reflection).
 * Give it key={goalId} so switching goals starts again at the default week.
 */
export function WeekReview({ goalId }: { goalId: number }) {
  const [week, setWeek] = useState<string | undefined>(undefined) // undefined: the server's default week
  const review = useQuery({ queryKey: ['review', goalId, week], queryFn: () => api.review(goalId, week) })

  if (review.isPending) return <SkeletonRows />
  if (review.isError) return <ErrorState error={review.error} onRetry={() => void review.refetch()} />
  const r = review.data
  const f = r.figures
  const cmp = r.comparison ?? {}

  const facts = [
    { term: 'Coverage', value: signedPct(f.coverage_gain_pct), detail: versus(cmp.coverage_gain_pct, pct) ?? `now ${pct(f.coverage_end_pct)}` },
    { term: 'Logged', value: hours(f.hours_logged), detail: versus(cmp.hours_logged, hours) ?? plural(f.logs, 'log') },
    { term: 'Days with logs', value: String(f.active_days), detail: versus(cmp.active_days, String) ?? 'of 7' },
    {
      term: 'Revisions',
      value: String(f.revisions ?? 0),
      detail: f.quizzes
        ? `${plural(f.quizzes, 'quiz', 'quizzes')}, average ${f.quiz_avg_pct}%`
        : (versus(cmp.revisions, String) ?? 'topics gone over again'),
    },
    {
      term: 'Plan done',
      value: f.planned_minutes ? `${Math.round((f.done_minutes / f.planned_minutes) * 100)}%` : '–',
      detail: f.planned_minutes ? `${f.done_minutes} of ${f.planned_minutes} min` : 'no session planned',
    },
  ]

  return (
    <section className="pt-8 pb-2" aria-labelledby="week-heading">
      <div className="flex flex-wrap items-center gap-x-3 gap-y-1">
        <h2 id="week-heading" className="text-heading text-ink">
          {r.current_week ? 'This week' : 'Week review'}
        </h2>
        <div className="flex items-center gap-0.5" role="group" aria-label="Week">
          <IconButton label="Previous week" onClick={() => setWeek(addDays(r.week_start, -7))}>
            <ChevronLeft size={16} aria-hidden />
          </IconButton>
          <span className="numerals text-body-sm text-ink-muted">{weekLabel(r.week_start, r.week_end)}</span>
          <IconButton label="Next week" disabled={r.current_week} onClick={() => setWeek(addDays(r.week_start, 7))}>
            <ChevronRight size={16} aria-hidden />
          </IconButton>
        </div>
        {r.first_snapshot && (
          <span className="rounded-full border border-hairline-strong px-2.5 py-0.5 text-caption text-ink-muted">First snapshot</span>
        )}
      </div>
      <p className="mt-1 max-w-[62ch] text-caption text-ink-subtle">
        {r.first_snapshot
          ? 'There is no earlier review to compare with, so this one shows the week as it is.'
          : `Compared with your review of the week of ${weekLabel(r.previous!.week_start, addDays(r.previous!.week_start, 6))}.`}{' '}
        Only levels and items your logs recorded count as progress; ticked blocks are effort.
      </p>

      <dl className="mt-5 grid grid-cols-2 gap-x-6 gap-y-5 border-y border-hairline py-5 md:grid-cols-5">
        {facts.map((x) => (
          <div key={x.term}>
            <dt className="text-caption text-ink-subtle">{x.term}</dt>
            <dd className="mt-1 numerals text-title text-ink">{x.value}</dd>
            <dd className="mt-0.5 text-caption text-ink-subtle">{x.detail}</dd>
          </div>
        ))}
      </dl>

      <div className="mt-6 grid gap-8 md:grid-cols-2">
        <Moved review={r} />
        <Stuck review={r} />
      </div>
      <Decisions review={r} />
      <Written key={`${goalId}-${r.week_start}`} goalId={goalId} review={r} />
    </section>
  )
}

function LevelChange({ from, to, color }: { from: MasteryLevel | null; to: MasteryLevel | null; color: string }) {
  if (to == null) return null
  return (
    <span className="inline-flex items-center gap-1.5 text-body-sm text-ink-muted">
      <StationMark level={to} color={color} />
      {from != null && from !== to ? `${MASTERY_LABELS[from]} → ${MASTERY_LABELS[to]}` : MASTERY_LABELS[to]}
    </span>
  )
}

function Moved({ review }: { review: WeeklyReview }) {
  return (
    <div>
      <h3 className="text-body font-semibold text-ink">Moved</h3>
      {review.moved.length === 0 ? (
        <p className="mt-2 text-body-sm text-ink-subtle">No level or item changed this week.</p>
      ) : (
        <ul className="mt-2 divide-y divide-hairline">
          {review.moved.map((m) => {
            const items = [
              m.concepts_done.length ? plural(m.concepts_done.length, 'concept') : '',
              m.outcomes_done.length ? plural(m.outcomes_done.length, 'outcome') : '',
            ].filter(Boolean)
            return (
              <li key={m.topic_id} className="py-2.5">
                <p className="text-body text-ink">{m.title}</p>
                <p className="mt-0.5 flex flex-wrap items-center gap-x-3 gap-y-0.5 text-caption text-ink-subtle">
                  <LevelChange from={m.from_level} to={m.to_level} color={lineColor(m.module_index)} />
                  {items.length > 0 && <span>{items.join(', ')} marked</span>}
                  {m.focus && <span>focus: {m.focus}</span>}
                  {m.evidence.length > 0 && <span>{m.evidence.join(', ')}</span>}
                </p>
              </li>
            )
          })}
        </ul>
      )}
    </div>
  )
}

function Stuck({ review }: { review: WeeklyReview }) {
  const { topics, skipped_blocks, unmatched_logs, quiet_focuses } = review.stuck
  const overdue = review.stuck.overdue_revisions ?? []
  const nothing =
    !topics.length && !skipped_blocks.length && !unmatched_logs.length && !quiet_focuses.length && !overdue.length
  return (
    <div>
      <h3 className="text-body font-semibold text-ink">Stuck</h3>
      {nothing ? (
        <p className="mt-2 text-body-sm text-ink-subtle">Nothing stuck this week.</p>
      ) : (
        <ul className="mt-2 divide-y divide-hairline">
          {topics.map((t) => (
            <li key={`t${t.topic_id}`} className="py-2.5">
              <p className="text-body text-ink">{t.title}</p>
              <p className="mt-0.5 flex flex-wrap items-center gap-x-3 text-caption text-ink-subtle">
                <span className="inline-flex items-center gap-1.5 text-body-sm text-ink-muted">
                  <StationMark level={t.level} color={lineColor(t.module_index)} />
                  {MASTERY_LABELS[t.level]} {t.days} days ago, not practised since
                </span>
                {t.still_stuck && <span>still stuck since last review</span>}
              </p>
            </li>
          ))}
          {overdue.map((t) => (
            <li key={`r${t.topic_id}`} className="py-2.5">
              <p className="text-body text-ink">{t.title}</p>
              <p className="mt-0.5 flex flex-wrap items-center gap-x-3 text-caption text-ink-subtle">
                <span className="inline-flex items-center gap-1.5 text-body-sm text-ink-muted">
                  <StationMark level={t.level} color={lineColor(t.module_index)} />
                  {MASTERY_LABELS[t.level]}, revision {t.overdue_days} days overdue
                </span>
              </p>
            </li>
          ))}
          {skipped_blocks.map((b) => (
            <li key={`b${b.block_id}`} className="py-2.5">
              <p className="text-body text-ink">Skipped: {b.title}</p>
              <p className="mt-0.5 text-caption text-ink-subtle">
                {b.minutes} min{b.note ? ` · “${b.note}”` : ''}
              </p>
            </li>
          ))}
          {unmatched_logs.length > 0 && (
            <li className="py-2.5">
              <p className="text-body text-ink">
                {plural(unmatched_logs.length, 'log')} not matched to topics yet
              </p>
              <p className="mt-0.5 text-caption text-ink-subtle">
                They count once matched. <Link to="/logs" className="text-primary underline underline-offset-2">Open Logs</Link>
              </p>
            </li>
          )}
          {quiet_focuses.map((q) => (
            <li key={`f${q.focus_id}`} className="py-2.5">
              <p className="text-body text-ink">Focus “{q.title}”: nothing finished</p>
              <p className="mt-0.5 text-caption text-ink-subtle">{plural(q.open, 'topic')} still open</p>
            </li>
          ))}
        </ul>
      )}
    </div>
  )
}

function Decisions({ review }: { review: WeeklyReview }) {
  const { proposals, behind } = review.decisions
  if (!proposals.length && !behind) return null
  return (
    <div className="mt-6 flex items-start gap-2 text-body-sm text-ink-muted">
      <CircleAlert size={16} aria-hidden className="mt-0.5 shrink-0 text-warning" />
      <p>
        {behind && 'You are behind your target date: ask your agent to propose a re-plan, or change the date on Roadmap. '}
        {proposals.length > 0 && (
          <>
            {plural(proposals.length, 'suggested change')} {proposals.length === 1 ? 'waits' : 'wait'} for you on{' '}
            <Link to="/changes" className="text-primary underline underline-offset-2">
              Changes
            </Link>
            .
          </>
        )}
      </p>
    </div>
  )
}

function Written({ goalId, review }: { goalId: number; review: WeeklyReview }) {
  const saved = review.saved
  const [editing, setEditing] = useState(false)
  const [summary, setSummary] = useState(saved?.summary ?? '')
  const [actions, setActions] = useState<ReviewNextAction[]>(saved?.next_actions ?? [])
  const [reflection, setReflection] = useState(saved?.reflection ?? '')
  const [warnings, setWarnings] = useState<string[]>([])
  const save = useWrite(
    (body: ReviewFields) => api.saveReview(goalId, review.week_start, body),
    (r) => {
      setWarnings(r.warnings ?? [])
      setEditing(false)
    },
  )

  const start = () => {
    setSummary(saved?.summary ?? '')
    setActions(saved?.next_actions ?? [])
    setReflection(saved?.reflection ?? '')
    setEditing(true)
  }

  if (editing) {
    return (
      <form
        className="mt-8 max-w-[680px] space-y-4 border-t border-hairline pt-6"
        onSubmit={(e) => {
          e.preventDefault()
          save.mutate({
            summary,
            next_actions: actions.filter((a) => a.text.trim()).map((a) => ({ text: a.text.trim(), topic_id: a.topic_id })),
            reflection,
          })
        }}
      >
        <TextArea label="Summary" value={summary} onChange={(e) => setSummary(e.target.value)} rows={3} />
        <ListEditor
          label="Next actions"
          hint="One to three things to do in the coming week."
          items={actions.map((a) => a.text)}
          onChange={(texts) => setActions(texts.slice(0, 3).map((text, i) => ({ text, topic_id: actions[i]?.topic_id ?? null })))}
          addLabel="Add an action"
          numbered
        />
        <TextArea
          label="Reflection"
          hint="Your own words: what went well, what was hard."
          value={reflection}
          onChange={(e) => setReflection(e.target.value)}
          rows={3}
        />
        <FormError error={save.error} />
        <div className="flex gap-2">
          <Button variant="primary" type="submit" disabled={save.isPending}>
            {save.isPending ? 'Saving…' : 'Save review'}
          </Button>
          <Button variant="quiet" onClick={() => setEditing(false)}>
            Cancel
          </Button>
        </div>
      </form>
    )
  }

  if (!saved) {
    return (
      <div className="mt-8 border-t border-hairline pt-6">
        <p className="max-w-[62ch] text-body-sm text-ink-muted">
          No review written for this week yet. Ask your agent to <span className="text-ink">do my weekly review</span>, or write it
          yourself.
        </p>
        <Button className="mt-3" onClick={start}>
          Write the review
        </Button>
      </div>
    )
  }

  return (
    <div className="mt-8 max-w-[680px] border-t border-hairline pt-6">
      <Warnings items={warnings} />
      {saved.summary && <RichText text={saved.summary} className="text-[1rem] leading-relaxed text-ink" />}
      {saved.next_actions.length > 0 && (
        <>
          <h3 className="mt-5 text-body font-semibold text-ink">Next</h3>
          <ol className="mt-1.5 list-decimal space-y-1 pl-5 text-body text-ink-muted marker:text-ink-subtle">
            {saved.next_actions.map((a, i) => (
              <li key={i}>{a.text}</li>
            ))}
          </ol>
        </>
      )}
      {saved.reflection && (
        <>
          <h3 className="mt-5 text-body font-semibold text-ink">Your reflection</h3>
          <p className="mt-1.5 whitespace-pre-line text-body text-ink-muted">{saved.reflection}</p>
        </>
      )}
      <div className="mt-4 flex items-center gap-3">
        <Button onClick={start}>{saved.reflection ? 'Edit' : 'Edit or add a reflection'}</Button>
        <span className="text-caption text-ink-subtle">Last written by {saved.created_by === 'you' ? 'you' : 'your agent'}</span>
      </div>
    </div>
  )
}
