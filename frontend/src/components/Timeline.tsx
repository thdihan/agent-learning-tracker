import { useQuery } from '@tanstack/react-query'
import { AlertTriangle, CalendarPlus } from 'lucide-react'
import { useId, useState } from 'react'
import { api, type DatesFields, type Timeline as TimelineData, type TimelineModule } from '../lib/api'
import { lineColor } from '../lib/lines'
import { useWrite } from '../lib/useWrite'
import { Button, FormError } from './Form'
import { LineBullet } from './LineBullet'
import { ErrorState, SkeletonRows } from './States'

const DAY = 86_400_000
const at = (iso: string) => new Date(`${iso}T00:00:00Z`).getTime()
const fmt = (iso: string, year = false) =>
  new Date(`${iso}T00:00:00Z`).toLocaleDateString(undefined, {
    weekday: year ? undefined : 'short',
    month: 'short',
    day: 'numeric',
    year: year ? 'numeric' : undefined,
    timeZone: 'UTC',
  })

function inDays(days: number): string {
  if (days === 0) return 'today'
  if (days === 1) return 'tomorrow'
  if (days < 0) return `${-days} ${days === -1 ? 'day' : 'days'} ago`
  return `in ${days} days`
}

/**
 * The roadmap against the calendar: each module as a stretch of its line from the previous
 * module's date to its own, filled as far as it is covered, with today and the goal's target
 * marked. Dates are set here, one at a time; what doesn't fit is said in words.
 */
export function Timeline({ goalId }: { goalId: number }) {
  const timeline = useQuery({ queryKey: ['timeline', goalId], queryFn: () => api.timeline(goalId) })
  if (timeline.isPending) return <SkeletonRows rows={4} />
  if (timeline.isError) return <ErrorState error={timeline.error} onRetry={() => void timeline.refetch()} />
  const t = timeline.data
  const dated = t.modules.flatMap((m) => (m.target_date ? [at(m.target_date)] : []))
  const start = Math.min(at(t.start_day), at(t.today))
  const end = Math.max(at(t.today) + 14 * DAY, t.target_date ? at(t.target_date) : 0, ...dated)
  const x = (iso: string) => ((at(iso) - start) / (end - start)) * 100
  // Each module's stretch starts at the latest date before it in roadmap order.
  const starts = t.modules.reduce<string[]>((acc, _m, i) => {
    const prev = i === 0 ? t.start_day : acc[i - 1]
    const before = t.modules[i - 1]?.target_date
    acc.push(before && at(before) >= at(prev) ? before : prev)
    return acc
  }, [])

  return (
    <section aria-labelledby="timeline-heading" className="pb-4">
      <h3 id="timeline-heading" className="text-heading text-ink">
        Timeline
      </h3>
      <p className="mt-1 max-w-[68ch] text-body-sm text-ink-subtle">
        From {fmt(t.start_day, true)} to {t.target_date ? `your target, ${fmt(t.target_date, true)}` : 'no target date yet'}.
        {t.hours_per_week ? ` You cover about ${t.hours_per_week} h of the roadmap a week.` : ''} Dates are yours: set
        them here or ask your agent to suggest some.
      </p>
      <Warnings items={t.warnings.map((w) => `The goal: ${w}`)} />
      <NeedsADate timeline={t} />

      <div className="mt-6 hidden md:grid md:grid-cols-[200px_minmax(0,1fr)] md:gap-x-4" aria-hidden>
        <span />
        <div className="relative h-6 text-caption text-ink-subtle">
          <span className="absolute left-0">{fmt(t.start_day)}</span>
          <AxisMark left={x(t.today)} label="Today" />
          {t.target_date && <AxisMark left={x(t.target_date)} label="Target" />}
        </div>
      </div>
      <ol className="divide-y divide-hairline border-y border-hairline md:mt-1">
        {t.modules.map((m, i) => (
          <ModuleLine key={m.id} goalId={goalId} m={m} from={starts[i]} x={x} today={t.today} target={t.target_date} />
        ))}
      </ol>
    </section>
  )
}

function AxisMark({ left, label }: { left: number; label: string }) {
  return (
    <span
      className={`absolute whitespace-nowrap ${left > 92 ? '-translate-x-full' : left < 8 ? '' : '-translate-x-1/2'}`}
      style={{ left: `${left}%` }}
    >
      {label}
    </span>
  )
}

function ModuleLine({
  goalId,
  m,
  from,
  x,
  today,
  target,
}: {
  goalId: number
  m: TimelineModule
  from: string
  x: (iso: string) => number
  today: string
  target: string | null
}) {
  const color = lineColor(m.index)
  const left = x(from)
  const width = m.target_date ? Math.max(x(m.target_date) - left, 0.8) : 0
  const due = m.target_date
    ? `Due ${fmt(m.target_date)}${m.done ? '' : ` · ${inDays(m.days_left ?? 0)}`}`
    : m.done
      ? 'Done'
      : 'No date'
  const facts = [
    due,
    `${Math.round(m.coverage_pct)}% covered`,
    m.done ? null : `${m.hours_left} h left`,
    m.needed_hours_per_week != null ? `about ${m.needed_hours_per_week} h a week` : null,
  ].filter(Boolean)
  return (
    <li className="py-3 md:grid md:grid-cols-[200px_minmax(0,1fr)] md:items-center md:gap-x-4">
      <div className="flex min-w-0 items-center gap-2">
        <LineBullet index={m.index} />
        <span className="min-w-0 text-body text-ink">{m.title}</span>
      </div>
      <div className="min-w-0">
        <div className="relative mt-2 hidden h-4 md:mt-0 md:block" aria-hidden>
          <span className="absolute inset-x-0 top-1/2 h-px bg-hairline" />
          <span className="absolute top-0 bottom-0 w-0.5 rounded-full bg-signal" style={{ left: `${x(today)}%` }} />
          {target && (
            <span
              className="absolute top-0 bottom-0 border-l border-dashed border-ink-subtle"
              style={{ left: `${x(target)}%` }}
            />
          )}
          {width > 0 && (
            <span
              className="absolute top-1/2 h-1.5 -translate-y-1/2 overflow-hidden rounded-full"
              style={{ left: `${left}%`, width: `${width}%`, background: `color-mix(in srgb, ${color} 30%, transparent)` }}
            >
              <span className="block h-full rounded-full" style={{ width: `${m.coverage_pct}%`, background: color }} />
            </span>
          )}
        </div>
        <div className="mt-1.5 flex flex-wrap items-center gap-x-3 gap-y-1.5">
          <p className="text-caption text-ink-subtle tabular">{facts.join(' · ')}</p>
          {!m.done && <DateField goalId={goalId} kind="module" id={m.id} value={m.target_date} label={m.title} compact />}
        </div>
        <Warnings items={m.warnings} />
      </div>
    </li>
  )
}

function Warnings({ items }: { items: string[] }) {
  if (!items.length) return null
  return (
    <ul className="mt-1.5 space-y-0.5 text-body-sm text-warning">
      {items.map((w) => (
        <li key={w} className="flex items-start gap-1.5">
          <AlertTriangle size={14} aria-hidden className="mt-[3px] shrink-0" />
          <span>{w.charAt(0).toUpperCase() + w.slice(1)}</span>
        </li>
      ))}
    </ul>
  )
}

function NeedsADate({ timeline: t }: { timeline: TimelineData }) {
  const [open, setOpen] = useState(false)
  const items = t.needs_a_date
  if (!items.length) return null
  const kind = { goal: 'Goal', module: 'Module', focus: 'Focus' } as const
  return (
    <div className="mt-5 rounded-md border border-hairline bg-surface-1">
      <button
        type="button"
        aria-expanded={open}
        onClick={() => setOpen((o) => !o)}
        className="flex w-full items-center gap-2 rounded-md px-4 py-3 text-left text-body-sm text-ink hover:bg-surface-2/60"
      >
        <CalendarPlus size={15} aria-hidden className="text-ink-subtle" />
        <span className="font-medium">
          {items.length} {items.length === 1 ? 'thing needs' : 'things need'} a date
        </span>
        <span className="text-ink-subtle">{open ? 'Hide' : 'Show'}</span>
      </button>
      {open && (
        <ul className="divide-y divide-hairline border-t border-hairline">
          {items.map((it) => (
            <li key={`${it.kind}-${it.id}`} className="flex flex-wrap items-center justify-between gap-2 px-4 py-2.5">
              <span className="min-w-0 text-body-sm">
                <span className="mr-2 text-caption text-ink-subtle">{kind[it.kind]}</span>
                <span className="text-ink">{it.title}</span>
              </span>
              <DateField goalId={t.goal_id} kind={it.kind} id={it.id} value={null} label={it.title} />
            </li>
          ))}
        </ul>
      )}
    </div>
  )
}

/** A date input that saves through PUT /dates (recorded as yours, undoable on Changes). */
export function DateField({
  goalId,
  kind,
  id,
  value,
  label,
  compact = false,
}: {
  goalId: number
  kind: 'goal' | 'module' | 'focus'
  id: number
  value: string | null
  label: string
  compact?: boolean
}) {
  const inputId = useId()
  const [date, setDate] = useState(value ?? '')
  const save = useWrite((d: string | null) => {
    const body: DatesFields =
      kind === 'goal'
        ? { goal: d }
        : kind === 'module'
          ? { modules: [{ module_id: id, date: d }] }
          : { focuses: [{ focus_id: id, date: d }] }
    return api.setDates(goalId, body)
  })
  const changed = (date || null) !== value
  return (
    <form
      className="flex flex-wrap items-center gap-1.5"
      onSubmit={(e) => {
        e.preventDefault()
        save.mutate(date || null)
      }}
    >
      <label htmlFor={inputId} className="sr-only">
        Target date for {label}
      </label>
      <input
        id={inputId}
        type="date"
        value={date}
        onChange={(e) => setDate(e.target.value)}
        className={`${compact ? 'h-8' : 'h-9'} rounded-md border border-hairline-strong bg-surface-1 px-2 text-body-sm text-ink hover:border-ink-subtle focus:border-primary`}
      />
      {changed && (
        <Button type="submit" variant="primary" className={compact ? 'h-8' : ''} disabled={save.isPending}>
          {date ? 'Save date' : 'Clear date'}
        </Button>
      )}
      <FormError error={save.error} />
    </form>
  )
}
