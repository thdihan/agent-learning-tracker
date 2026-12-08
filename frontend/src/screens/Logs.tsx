import { useQuery } from '@tanstack/react-query'
import { ArrowRight, Check, Plus } from 'lucide-react'
import { useState } from 'react'
import { Button } from '../components/Form'
import { LogForm, SetLevelsForm } from '../components/LogForm'
import { ScreenHeader } from '../components/Layout'
import { MasteryPips } from '../components/Mastery'
import { EmptyState, ErrorState, SkeletonRows } from '../components/States'
import { api, type GoalSnapshot, type LogEntry, type LogMatch } from '../lib/api'
import { dayLabel, hours, pct, signedPct } from '../lib/format'
import { useJustChanged, useSelectedGoal } from '../lib/hooks'
import { MASTERY_LABELS } from '../lib/mastery'
import { GoalPicker } from '../components/GoalPicker'

const LOG_PHRASE = 'Log my day: read chapter 3 on networking and built a bridge network with two containers. About 2 hours.'

export function LogsScreen() {
  const { goals, list, selected, select } = useSelectedGoal()
  const logs = useQuery({
    queryKey: ['logs', selected?.goal_id],
    queryFn: () => api.logs(selected!.goal_id),
    enabled: selected != null && selected.status === 'active',
  })
  const [logging, setLogging] = useState(false)
  const active = selected != null && selected.status === 'active'

  return (
    <>
      <ScreenHeader title="Logs">
        <div className="flex flex-1 flex-wrap items-center justify-end gap-2 md:flex-none">
          <GoalPicker list={list} selected={selected} select={select} />
          {active && !logging && (
            <Button variant="primary" onClick={() => setLogging(true)}>
              <Plus size={15} aria-hidden /> Log a session
            </Button>
          )}
        </div>
      </ScreenHeader>
      <div className="max-w-[880px]">
        {active && logging && (
          <LogForm goalId={selected.goal_id} today={selected.today.day} onDone={() => setLogging(false)} />
        )}
        {goals.isPending ? (
          <SkeletonRows />
        ) : goals.isError ? (
          <ErrorState error={goals.error} onRetry={() => void goals.refetch()} />
        ) : !selected ? (
          <EmptyState
            title="No goal yet"
            body="Logs count toward a goal. Ask your agent to build one from the resources you want to learn from."
            phrase={'Use the build_roadmap prompt with these resources:\n- <link to a roadmap or course>'}
          />
        ) : selected.status !== 'active' ? (
          <EmptyState
            title="Approve the roadmap first"
            body={`“${selected.title}” is still a draft. Logs start counting once you approve it.`}
            phrase="The roadmap looks good. Approve and activate it."
          />
        ) : logs.isPending ? (
          <SkeletonRows />
        ) : logs.isError ? (
          <ErrorState error={logs.error} onRetry={() => void logs.refetch()} />
        ) : logs.data.length === 0 ? (
          <EmptyState
            title="No logs yet"
            body="At the end of a session, log what you did: press Log a session and set where you are with each topic, or tell your agent and it matches your words to topics. Coverage updates here."
            phrase={LOG_PHRASE}
          />
        ) : (
          <LogList logs={logs.data} snapshot={selected} />
        )}
      </div>
    </>
  )
}

function LogList({ logs, snapshot }: { logs: LogEntry[]; snapshot: GoalSnapshot }) {
  const days = new Map<string, LogEntry[]>()
  for (const log of logs) days.set(log.day, [...(days.get(log.day) ?? []), log])
  const today = snapshot.today.day

  return (
    <>
      <TodayLine snapshot={snapshot} />
      {[...days].map(([day, entries]) => {
        const logged = entries.reduce((sum, l) => sum + (l.hours ?? 0), 0)
        return (
          <section key={day} aria-labelledby={`day-${day}`} className="pt-8">
            <div className="flex items-baseline justify-between gap-4 border-b border-hairline pb-2">
              <h2 id={`day-${day}`} className="text-heading text-ink">
                {dayLabel(day, today)}
              </h2>
              {logged > 0 && <span className="text-body-sm text-ink-subtle tabular">{hours(logged)} logged</span>}
            </div>
            <ol>
              {entries.map((log) => (
                <LogRow key={log.id} log={log} goalId={snapshot.goal_id} />
              ))}
            </ol>
          </section>
        )
      })}
    </>
  )
}

function TodayLine({ snapshot }: { snapshot: GoalSnapshot }) {
  const { coverage_delta_pct: gained, hours_logged } = snapshot.today
  const changed = useJustChanged(gained)
  return (
    <p className={`mt-6 rounded-sm text-body text-ink-subtle tabular ${changed}`}>
      {snapshot.today.logs === 0 ? (
        <>Nothing logged today yet. Coverage is {pct(snapshot.coverage_pct)}.</>
      ) : (
        <>
          Today: <span className={gained > 0 ? 'text-success' : 'text-ink-muted'}>{signedPct(gained)}</span> coverage
          {hours_logged > 0 && <> from {hours(hours_logged)}</>}. Goal now at{' '}
          <span className="text-ink-muted">{pct(snapshot.coverage_pct)}</span>.
        </>
      )}
    </p>
  )
}

function LogRow({ log, goalId }: { log: LogEntry; goalId: number }) {
  const changed = useJustChanged(`${log.status}:${log.matches.length}`)
  const [setting, setSetting] = useState(false)
  const gained = log.coverage_after != null && log.coverage_before != null ? log.coverage_after - log.coverage_before : 0
  return (
    <li className={`border-b border-hairline py-4 ${changed}`}>
      <div className="flex flex-wrap items-baseline justify-between gap-x-4 gap-y-1">
        <p className="max-w-[68ch] whitespace-pre-wrap text-body text-ink-muted">{log.raw_text}</p>
        <span className="shrink-0 text-body-sm text-ink-subtle tabular">
          {log.hours != null && hours(log.hours)}
          {log.status === 'matched' && gained !== 0 && (
            <>
              {log.hours != null && ' · '}
              <span className="text-success">{signedPct(Math.round(gained * 100) / 100)}</span>
            </>
          )}
        </span>
      </div>

      {log.status === 'waiting' ? (
        setting ? (
          <SetLevelsForm goalId={goalId} logId={log.id} onDone={() => setSetting(false)} />
        ) : (
          <p className="mt-2 flex flex-wrap items-center gap-x-3 gap-y-1 text-body-sm text-warning">
            Waiting for your agent to match this log to topics.
            <Button variant="quiet" className="h-7 text-primary-hover" onClick={() => setSetting(true)}>
              Set the levels yourself
            </Button>
          </p>
        )
      ) : log.matches.length === 0 ? (
        <p className="mt-2 text-body-sm text-ink-subtle">No roadmap topics moved from this log.</p>
      ) : (
        <ul className="mt-3 space-y-1.5" aria-label="Topics this log moved">
          {log.matches.map((m) => (
            <MatchRow key={m.topic_id} match={m} />
          ))}
        </ul>
      )}
    </li>
  )
}

function MatchRow({ match: m }: { match: LogMatch }) {
  return (
    <li className="grid grid-cols-1 gap-x-4 gap-y-0.5 text-body-sm md:grid-cols-[1fr_auto]">
      <span className="min-w-0 truncate text-ink-muted" title={m.topic}>
        {m.topic}
      </span>
      <span className="flex flex-wrap items-center gap-x-2 text-ink-subtle">
        <span className="inline-flex items-center gap-1.5">
          <MasteryPips level={m.from} />
          {MASTERY_LABELS[m.from]}
        </span>
        <ArrowRight size={12} aria-label="to" className="text-ink-tertiary" />
        <span className="inline-flex items-center gap-1.5 text-ink-muted">
          <MasteryPips level={m.to} />
          {MASTERY_LABELS[m.to]}
        </span>
        {m.set_by === 'you' ? (
          <span>· set by you</span>
        ) : (
          <span className="tabular" title="How sure the agent was">
            · {Math.round(m.confidence * 100)}% sure
          </span>
        )}
        {m.evidence_kind && <span>· {m.evidence_kind}</span>}
        {m.learner_confirmed && m.set_by !== 'you' && (
          <span className="inline-flex items-center gap-1">
            · <Check size={12} aria-hidden className="text-ink-tertiary" /> you confirmed
          </span>
        )}
      </span>
    </li>
  )
}
