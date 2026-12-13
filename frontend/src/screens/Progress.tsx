import { keepPreviousData, useQuery } from '@tanstack/react-query'
import { CircleAlert, CircleCheck, Info } from 'lucide-react'
import { useState } from 'react'
import { ChartSection, ColumnChart, LineChart } from '../components/charts'
import { ScreenHeader } from '../components/Layout'
import { LineBullet } from '../components/LineBullet'
import { lineColor } from '../lib/lines'
import { MasteryPips } from '../components/Mastery'
import { EmptyState, ErrorState, SkeletonRows } from '../components/States'
import { api, type MasteryLevel, type ProgressPoint, type ProgressReport } from '../lib/api'
import { hours, longDay, pct, shortDay, signedPct } from '../lib/format'
import { MASTERY_LABELS } from '../lib/mastery'
import { useSelectedGoal } from '../lib/hooks'
import { GoalPicker } from '../components/GoalPicker'
import { WeekReview } from '../components/WeekReview'
import { Replan } from '../components/Replan'

const RANGES = [
  { days: 30, label: '30 days' },
  { days: 90, label: '90 days' },
  { days: 3650, label: 'All' },
] as const

export function ProgressScreen() {
  const { goals, list, selected, select } = useSelectedGoal()
  const [days, setDays] = useState<number>(30)
  const report = useQuery({
    queryKey: ['progress', selected?.goal_id, days],
    queryFn: () => api.progress(selected!.goal_id, days),
    enabled: selected != null,
    placeholderData: keepPreviousData, // a new range keeps the frame while it loads
  })

  return (
    <>
      <ScreenHeader title="Progress">
        <GoalPicker list={list} selected={selected} select={select} />
      </ScreenHeader>
      {goals.isPending ? (
        <SkeletonRows />
      ) : goals.isError ? (
        <ErrorState error={goals.error} onRetry={() => void goals.refetch()} />
      ) : !selected ? (
        <EmptyState
          title="No goal yet"
          body="Progress over time, your pace against the target date and a breakdown by module appear once a goal is active."
          phrase={'Use the build_roadmap prompt with these resources:\n- <link to a roadmap or course>'}
        />
      ) : report.isPending ? (
        <SkeletonRows />
      ) : report.isError ? (
        <ErrorState error={report.error} onRetry={() => void report.refetch()} />
      ) : report.data.pace.status === 'no_data' ? (
        <EmptyState
          title="No logs yet"
          body="Coverage over time, hours per day and your pace against the target date appear after your first log."
          phrase="Here's what I did today: <what you studied, built or practised, and for how long>"
        />
      ) : (
        <div className={`max-w-[960px] transition-opacity duration-150 ${report.isPlaceholderData ? 'opacity-60' : ''}`}>
          {selected.status === 'active' && <WeekReview key={selected.goal_id} goalId={selected.goal_id} />}
          <PaceSummary report={report.data} />
          {selected.status === 'active' && <Replan key={`replan-${selected.goal_id}`} goalId={selected.goal_id} />}
          <div className="mb-6 flex items-center gap-1" role="group" aria-label="Time range">
            {RANGES.map((r) => (
              <button
                key={r.days}
                type="button"
                onClick={() => setDays(r.days)}
                aria-pressed={days === r.days}
                className={`h-7 rounded-sm px-2.5 text-body-sm transition-colors duration-150 ${
                  days === r.days ? 'bg-surface-2 text-ink' : 'text-ink-subtle hover:bg-surface-1 hover:text-ink-muted'
                }`}
              >
                {r.label}
              </button>
            ))}
          </div>
          <CoverageSection series={report.data.series} />
          <HoursSection series={report.data.series} />
          <ModulesSection modules={report.data.modules} />
        </div>
      )}
    </>
  )
}

const dateLabel = (iso: string) =>
  new Date(`${iso}T00:00:00Z`).toLocaleDateString(undefined, { month: 'short', day: 'numeric', year: 'numeric', timeZone: 'UTC' })

function weeksBetween(a: string, b: string): number {
  return Math.round((Date.parse(`${b}T00:00:00Z`) - Date.parse(`${a}T00:00:00Z`)) / (7 * 86400000))
}

function PaceSummary({ report }: { report: ProgressReport }) {
  const { pace, week, streak } = report
  const target = pace.target_date
  const projected = pace.projected_finish
  let tone: 'good' | 'warn' | 'neutral' = 'neutral'
  let word = ''
  let sentence = ''
  switch (pace.status) {
    case 'done':
      tone = 'good'
      word = 'Complete'
      sentence = 'Every topic in this roadmap is applied.'
      break
    case 'on_track': {
      tone = 'good'
      word = 'On track'
      const ahead = target && projected ? weeksBetween(projected, target) : 0
      sentence = `At your recent pace you finish around ${dateLabel(projected!)}${
        ahead >= 1 ? `, ${ahead === 1 ? 'a week' : `${ahead} weeks`} before your target of ${dateLabel(target!)}` : `, in time for ${dateLabel(target!)}`
      }.`
      break
    }
    case 'behind':
      tone = 'warn'
      word = 'Behind'
      sentence = `To finish by ${dateLabel(target!)} you need about ${hours(pace.needed_hours_per_week ?? 0)} of roadmap a week; lately you cover ${hours(pace.covered_hours_per_week)}.${
        projected ? ` At this pace you finish around ${dateLabel(projected)}.` : ''
      }`
      break
    case 'past_due':
      tone = 'warn'
      word = 'Past target'
      sentence = `Your target date, ${dateLabel(target!)}, has passed with ${hours(pace.remaining_hours)} of roadmap left.${
        projected ? ` At your recent pace you finish around ${dateLabel(projected)}.` : ''
      }`
      break
    default:
      word = 'No target date'
      sentence = projected
        ? `At your recent pace you finish around ${dateLabel(projected)}.`
        : 'Nothing covered in recent weeks, so there is no finish date to project yet.'
  }
  const Icon = tone === 'good' ? CircleCheck : tone === 'warn' ? CircleAlert : Info
  const iconColor = tone === 'good' ? 'text-success' : tone === 'warn' ? 'text-warning' : 'text-ink-subtle'

  const facts = [
    { term: 'Coverage', value: pct(report.coverage_pct), detail: `${signedPct(week.coverage_delta_pct)} this week` },
    {
      term: 'Roadmap per week',
      value: hours(pace.covered_hours_per_week),
      detail: pace.needed_hours_per_week != null && pace.status !== 'done' ? `${hours(pace.needed_hours_per_week)} needed` : `${hours(pace.remaining_hours)} left`,
    },
    {
      term: 'Logged this week',
      value: hours(week.hours_logged),
      detail: pace.planned_hours_per_week ? `plan ${hours(pace.planned_hours_per_week)} a week` : `${hours(pace.logged_hours_per_week)} a week on average`,
    },
    {
      term: 'Streak',
      value: streak.current_days === 1 ? '1 day' : `${streak.current_days} days`,
      detail: `${streak.active_days_28} of the last 28 days`,
    },
  ]

  return (
    <section className="pt-8 pb-6" aria-labelledby="pace-heading">
      <h2 id="pace-heading" className="flex items-center gap-2 text-heading text-ink">
        <Icon size={16} aria-hidden className={iconColor} />
        {word}
      </h2>
      <p className="mt-1.5 max-w-[62ch] text-[1rem] leading-relaxed text-ink-muted">{sentence}</p>
      <p className="mt-1 text-caption text-ink-subtle">
        Pace is measured over the last {pace.window_days} days in roadmap hours: topic estimates weighted by mastery.
      </p>
      <dl className="mt-6 grid grid-cols-2 gap-x-6 gap-y-5 border-y border-hairline py-5 md:grid-cols-4">
        {facts.map((f) => (
          <div key={f.term}>
            <dt className="text-caption text-ink-subtle">{f.term}</dt>
            <dd className="mt-1 numerals text-title text-ink">{f.value}</dd>
            <dd className="mt-0.5 text-caption text-ink-subtle">{f.detail}</dd>
          </div>
        ))}
      </dl>
    </section>
  )
}

function SeriesTable({ series, columns }: {
  series: ProgressPoint[]
  columns: { label: string; cell: (p: ProgressPoint) => string }[]
}) {
  return (
    <table className="w-full text-body-sm tabular">
      <thead className="sticky top-0 bg-surface-1 text-left text-caption text-ink-subtle">
        <tr>
          <th className="px-3 py-2 font-medium">Day</th>
          {columns.map((c) => (
            <th key={c.label} className="px-3 py-2 text-right font-medium">
              {c.label}
            </th>
          ))}
        </tr>
      </thead>
      <tbody>
        {[...series].reverse().map((p) => (
          <tr key={p.day} className="border-t border-hairline text-ink-muted">
            <td className="px-3 py-1.5">{longDay(p.day)}</td>
            {columns.map((c) => (
              <td key={c.label} className="px-3 py-1.5 text-right">
                {c.cell(p)}
              </td>
            ))}
          </tr>
        ))}
      </tbody>
    </table>
  )
}

function CoverageSection({ series }: { series: ProgressPoint[] }) {
  const top = Math.max(10, ...series.map((p) => p.coverage_pct))
  return (
    <ChartSection
      title="Coverage over time"
      caption="Share of the roadmap covered at the end of each day"
      table={
        <SeriesTable
          series={series}
          columns={[
            { label: 'Coverage', cell: (p) => pct(p.coverage_pct) },
            { label: 'Roadmap covered', cell: (p) => hours(p.hours_covered) },
          ]}
        />
      }
    >
      <LineChart
        data={series}
        value={(p) => p.coverage_pct}
        day={(p) => p.day}
        max={Math.min(100, top)}
        format={(v) => `${Math.round(v * 10) / 10}%`}
        label="Coverage over time"
        readout={(p) => ({
          title: shortDay(p.day),
          rows: [
            { value: pct(p.coverage_pct), label: 'covered' },
            { value: hours(p.hours_covered), label: 'of roadmap' },
          ],
        })}
      />
    </ChartSection>
  )
}

function HoursSection({ series }: { series: ProgressPoint[] }) {
  const total = series.reduce((sum, p) => sum + p.hours_logged, 0)
  const active = series.filter((p) => p.logs > 0).length
  return (
    <ChartSection
      title="Hours logged"
      caption={`${hours(Math.round(total * 10) / 10)} over ${active} ${active === 1 ? 'day' : 'days'} with logs`}
      table={
        <SeriesTable
          series={series}
          columns={[
            { label: 'Logged', cell: (p) => (p.hours_logged ? hours(p.hours_logged) : '–') },
            { label: 'Plan done', cell: (p) => (p.planned_minutes ? `${p.done_minutes} of ${p.planned_minutes} min` : '–') },
          ]}
        />
      }
    >
      <ColumnChart
        data={series}
        value={(p) => p.hours_logged}
        day={(p) => p.day}
        format={(v) => `${v}h`}
        label="Hours logged per day"
        readout={(p) => ({
          title: shortDay(p.day),
          rows: [
            { value: hours(p.hours_logged), label: p.logs === 1 ? '1 log' : `${p.logs} logs` },
            ...(p.planned_minutes ? [{ value: `${p.done_minutes}/${p.planned_minutes}`, label: 'plan min done' }] : []),
          ],
        })}
      />
    </ChartSection>
  )
}

/** Each module's bar is drawn in its own line colour, fuller for higher mastery. */
const SEGMENT_MIX = [0, 35, 65, 100] as const

function ModulesSection({ modules }: { modules: ProgressReport['modules'] }) {
  const [asTable, setAsTable] = useState(false)
  return (
    <section className="border-t border-hairline pt-5 pb-8" aria-labelledby="modules-heading">
      <div className="mb-4 flex flex-wrap items-baseline justify-between gap-x-4 gap-y-2">
        <div>
          <h2 id="modules-heading" className="text-heading text-ink">
            By module
          </h2>
          <p className="mt-0.5 text-body-sm text-ink-subtle">Estimated hours at each mastery level</p>
        </div>
        <div className="flex flex-wrap items-center gap-x-4 gap-y-1">
          <ul className="flex flex-wrap gap-x-4 gap-y-1 text-caption text-ink-subtle" aria-label="Legend">
            {([3, 2, 1, 0] as MasteryLevel[]).map((level) => (
              <li key={level} className="flex items-center gap-1.5">
                <span
                  className="h-2.5 w-3.5 rounded-[3px]"
                  style={{
                    backgroundColor: level === 0 ? 'var(--color-surface-3)' : `color-mix(in oklab, var(--color-ink-muted) ${SEGMENT_MIX[level]}%, var(--color-surface-3))`,
                  }}
                  aria-hidden
                />
                <MasteryPips level={level} />
                {MASTERY_LABELS[level]}
              </li>
            ))}
          </ul>
          <button
            type="button"
            onClick={() => setAsTable((v) => !v)}
            aria-pressed={asTable}
            className="h-7 rounded-sm px-2 text-caption text-ink-subtle transition-colors duration-150 hover:bg-surface-1 hover:text-ink"
          >
            {asTable ? 'Show chart' : 'Show table'}
          </button>
        </div>
      </div>
      {asTable ? (
        <div className="overflow-x-auto rounded-md border border-hairline">
          <table className="w-full text-body-sm tabular">
            <thead className="bg-surface-1 text-left text-caption text-ink-subtle">
              <tr>
                <th className="px-3 py-2 font-medium">Module</th>
                {[3, 2, 1, 0].map((l) => (
                  <th key={l} className="px-3 py-2 text-right font-medium">
                    {MASTERY_LABELS[l]}
                  </th>
                ))}
                <th className="px-3 py-2 text-right font-medium">Coverage</th>
              </tr>
            </thead>
            <tbody>
              {modules.map((m) => (
                <tr key={m.id} className="border-t border-hairline text-ink-muted">
                  <td className="px-3 py-1.5 text-ink">{m.title}</td>
                  {[3, 2, 1, 0].map((l) => (
                    <td key={l} className="px-3 py-1.5 text-right">
                      {hours(m.hours_by_level[l])}
                    </td>
                  ))}
                  <td className="px-3 py-1.5 text-right">{pct(m.coverage_pct)}</td>
                </tr>
              ))}
            </tbody>
          </table>
        </div>
      ) : (
        <ul className="space-y-3">
          {modules.map((m, i) => (
            <ModuleBar key={m.id} module={m} index={i} />
          ))}
        </ul>
      )}
    </section>
  )
}

function ModuleBar({ module, index }: { module: ProgressReport['modules'][number]; index: number }) {
  const total = module.hours_by_level.reduce((a, b) => a + b, 0)
  const [hover, setHover] = useState<number | null>(null)
  const order = [3, 2, 1, 0] as const
  const parts = order.filter((l) => module.hours_by_level[l] > 0)
  const describe = (l: number) => `${MASTERY_LABELS[l]}: ${hours(module.hours_by_level[l])}`
  return (
    <li className="grid grid-cols-[minmax(0,1fr)_64px] items-center gap-x-4 gap-y-2 md:grid-cols-[240px_minmax(0,1fr)_64px]">
      <span className="col-span-2 flex min-w-0 items-center gap-2.5 md:col-span-1">
        <LineBullet index={index} size="sm" />
        <span className="wrap-anywhere text-body-sm font-medium text-ink">{module.title}</span>
      </span>
      <div className="relative">
        <div
          className="flex h-3 gap-[2px]"
          role="img"
          aria-label={`${module.title}: ${parts.map(describe).join(', ')}`}
          onPointerLeave={() => setHover(null)}
        >
          {parts.map((l, i) => (
            <span
              key={l}
              onPointerEnter={() => setHover(l)}
              className={`h-full transition-opacity duration-150 ${i === 0 ? 'rounded-l-full' : ''} ${
                i === parts.length - 1 ? 'rounded-r-full' : ''
              } ${hover != null && hover !== l ? 'opacity-50' : ''}`}
              style={{
                width: `${(module.hours_by_level[l] / total) * 100}%`,
                backgroundColor:
                  l === 0
                    ? 'var(--color-surface-3)'
                    : `color-mix(in oklab, ${lineColor(index)} ${SEGMENT_MIX[l]}%, var(--color-surface-3))`,
              }}
            />
          ))}
        </div>
        {hover != null && (
          <p className="pointer-events-none absolute -top-8 left-0 rounded-sm border border-hairline-strong bg-surface-2 px-2 py-1 text-caption whitespace-nowrap text-ink shadow-[0_4px_16px_rgb(0_0_0/0.18)]">
            <span className="font-semibold tabular">{hours(module.hours_by_level[hover])}</span>{' '}
            <span className="text-ink-subtle">{MASTERY_LABELS[hover].toLowerCase()}</span>
          </p>
        )}
      </div>
      <span className="text-right numerals text-body font-bold text-ink">{pct(module.coverage_pct)}</span>
    </li>
  )
}
