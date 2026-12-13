import { useMutation, useQuery, useQueryClient } from '@tanstack/react-query'
import { Check, ChevronRight, LoaderCircle, Pencil, Plus } from 'lucide-react'
import { useMemo, useState } from 'react'
import { BlockDetail } from '../components/BlockDetail'
import { Button, FormError } from '../components/Form'
import { BlockForm, Candidates, PlanAdvice, PlanForm, StartPlan } from '../components/PlanEdit'
import { RowControls } from '../components/RoadmapEdit'
import { LineBullet } from '../components/LineBullet'
import { MasteryChip } from '../components/Mastery'
import { PauseGoal } from '../components/PauseGoal'
import { AiPlanProgress, PlanWithAI } from '../components/PlanWithAI'
import { ProgressBar } from '../components/ProgressBar'
import { RecallButtons } from '../components/Recall'
import { AgentPhrase, EmptyState, ErrorState, SkeletonRows } from '../components/States'
import { api, type BlockStatus, type DailyPlan, type GoalSnapshot, type PlanBlock, type Recall } from '../lib/api'
import { longDay, minutes, pct, signedPct } from '../lib/format'
import { isRunning, useJustChanged } from '../lib/hooks'
import { lineColor, topicLines } from '../lib/lines'
import { useAiPlanJob } from '../lib/useAiPlanJob'

const MODE_LABEL: Record<string, string> = {
  learn: 'Learn',
  practice: 'Practice',
  code: 'Code',
  project: 'Project',
  revise: 'Revise',
  mixed: 'Mixed',
}

/**
 * Today's session: an optional day plan that breaks today's slice of the roadmap (or of a focus) into
 * blocks with steps and sources. It lives under the focuses on Now. `goal` is the picked roadmap, or
 * null to combine every running roadmap.
 */
export function TodaySession({ goal, running, focus }: { goal: GoalSnapshot | null; running: GoalSnapshot[]; focus: (id: number) => void }) {
  const day = goal?.today.day ?? running[0]?.today.day
  return (
    <section aria-labelledby="session-h" className="mt-12 border-t border-hairline-strong pt-6">
      <h2 id="session-h" className="text-title text-ink">
        Today's session
      </h2>
      <p className="mt-1 max-w-[68ch] text-body-sm text-ink-subtle">
        {day ? `${longDay(day)}. ` : ''}Optional: a plan for today with concrete steps and sources. Ticking its blocks
        does not change coverage; ticking topics in a focus does.
      </p>
      {goal == null ? <CombinedDay running={running} focus={focus} /> : <GoalToday goal={goal} />}
    </section>
  )
}

/** Every running roadmap's plan for today, one section each, against the learner's daily hours. */
function CombinedDay({ running, focus }: { running: GoalSnapshot[]; focus: (id: number) => void }) {
  return (
    <>
      <DayBudgetLine count={running.length} />
      {running.map((g) => (
        <section key={g.goal_id} aria-labelledby={`day-goal-${g.goal_id}`} className="mt-6 border-t border-hairline pt-5">
          <div className="flex flex-wrap items-baseline justify-between gap-x-4 gap-y-1">
            <h3 id={`day-goal-${g.goal_id}`} className="text-heading text-ink">
              {g.title}
            </h3>
            <Button variant="quiet" onClick={() => focus(g.goal_id)}>
              Only this roadmap <ChevronRight size={14} aria-hidden />
            </Button>
          </div>
          <GoalToday goal={g} compact />
        </section>
      ))}
      <div className="mt-10 max-w-[620px] border-t border-hairline pt-6 pb-10">
        <p className="text-body-sm text-ink-subtle">
          Ticking a block does not change coverage; your log at the end of the day does. Tell your agent which roadmap it
          was for, or log it on Logs.
        </p>
        <AgentPhrase phrase="Log my day: <what you read, practised or built, for which roadmap, and roughly how long>" />
      </div>
    </>
  )
}

/** Hours planned today across all roadmaps, against the learner's hours a day. */
function DayBudgetLine({ count }: { count: number }) {
  const day = useQuery({ queryKey: ['day'], queryFn: api.day })
  if (!day.data) return null
  const { hours_per_day: perDay, planned_elsewhere: planned } = day.data
  const over = planned - perDay
  const mins = (h: number) => minutes(Math.round(h * 60))
  return (
    <div className="mt-4 max-w-[560px]">
      <p className="flex flex-wrap items-baseline gap-x-3 text-body text-ink-subtle">
        <span>
          <span className="numerals text-[1.5rem] font-extrabold text-ink">{planned > 0 ? mins(planned) : 'Nothing'}</span>{' '}
          planned across {count} roadmaps, of your {mins(perDay)} a day
        </span>
        {over > 0.01 ? (
          <span className="font-semibold text-warning">{mins(over)} over</span>
        ) : (
          planned > 0 && over < -0.01 && <span>{mins(-over)} free</span>
        )}
      </p>
      <div className="mt-2.5">
        <ProgressBar value={perDay ? (planned / perDay) * 100 : 0} label="Daily hours planned" />
      </div>
    </div>
  )
}

/** One roadmap's day: its plan, or the ways to make one. `compact` when shown in the combined day. */
function GoalToday({ goal, compact = false }: { goal: GoalSnapshot; compact?: boolean }) {
  const running = isRunning(goal)
  const plan = useQuery({
    queryKey: ['plan', goal.goal_id],
    queryFn: () => api.plan(goal.goal_id),
    enabled: running,
  })
  if (goal.status !== 'active')
    return (
      <EmptyState
        title="Approve the roadmap first"
        body={`“${goal.title}” is still a draft. Days can be planned once you approve it on Roadmap.`}
        phrase="The roadmap looks good. Approve and activate it."
      />
    )
  if (goal.paused)
    return (
      <EmptyState
        title="This roadmap is paused"
        body={`“${goal.title}” keeps its progress and notes, but gets no daily plans until you resume it.`}
        phrase={`Resume my ${goal.title} roadmap.`}
      >
        <PauseGoal goalId={goal.goal_id} paused variant="primary" />
      </EmptyState>
    )
  if (plan.isPending) return <SkeletonRows />
  if (plan.isError) return <ErrorState error={plan.error} onRetry={() => void plan.refetch()} />
  if (plan.data != null) return <PlanView plan={plan.data} snapshot={goal} compact={compact} />
  return (
    <>
      <div className={`max-w-[56ch] ${compact ? 'pt-1' : 'pt-4'}`}>
        {compact ? (
          <p className="text-body text-ink-subtle">No session planned for this roadmap today.</p>
        ) : (
          <>
            <h3 className="text-heading text-ink">No session planned</h3>
            <p className="mt-1 text-body text-ink-subtle">
              A session is built from your focus, the topics you skipped or got stuck on, and the hours you have.
            </p>
          </>
        )}
        <OtherPlans goalId={goal.goal_id} />
      </div>
      <PlanWithAI goalId={goal.goal_id} replace={false} />
      <Candidates goalId={goal.goal_id} title="Or pick topics yourself" />
      <div className="pt-4">
        <StartPlan goalId={goal.goal_id} />
      </div>
      {!compact && (
        <div className="max-w-[620px] pt-8 pb-10">
          <p className="text-body-sm text-ink-subtle">Or ask your agent:</p>
          <AgentPhrase phrase="Plan a session from my focus: 2 hours this evening, practice mode." />
        </div>
      )}
    </>
  )
}

/** When other roadmaps already have plans today, say how much of the day is left for this one. */
function OtherPlans({ goalId }: { goalId: number }) {
  const day = useQuery({ queryKey: ['day'], queryFn: api.day })
  const others = (day.data?.other_plans ?? []).filter((p) => p.goal_id !== goalId)
  if (!day.data || others.length === 0) return null
  const mins = (h: number) => minutes(Math.round(h * 60))
  const planned = others.reduce((sum, p) => sum + p.hours, 0)
  const left = Math.max(day.data.hours_per_day - planned, 0)
  return (
    <p className="mt-2 text-body-sm text-ink-muted">
      {others.map((p) => `${p.title} has ${mins(p.hours)}`).join(', ')} planned today, so{' '}
      {left > 0 ? `${mins(left)} of your ${mins(day.data.hours_per_day)} a day is left.` : `your ${mins(day.data.hours_per_day)} a day is used up.`}
    </p>
  )
}

function PlanView({ plan, snapshot, compact = false }: { plan: DailyPlan; snapshot: GoalSnapshot; compact?: boolean }) {
  const changed = useJustChanged(plan.updated_at)
  const progress = plan.minutes_planned ? (plan.minutes_done / plan.minutes_planned) * 100 : 0
  const meta = [minutes(Math.round(plan.hours * 60)), plan.window?.replace('-', '–'), MODE_LABEL[plan.mode] ?? plan.mode, plan.level].filter(Boolean)
  const open = plan.blocks.filter((b) => b.status === 'todo').length
  const gained = snapshot.today.coverage_delta_pct
  const [replanning, setReplanning] = useState(false)
  const [editing, setEditing] = useState(plan.blocks.length === 0)
  const [form, setForm] = useState<'plan' | 'block' | null>(null)
  // The roadmap tells which line (module) each block's topic is on.
  const tree = useQuery({ queryKey: ['tree', plan.goal_id], queryFn: () => api.tree(plan.goal_id) })
  const lines = useMemo(() => topicLines(tree.data), [tree.data])
  const next = plan.blocks.find((b) => b.status === 'todo')?.id

  return (
    <>
      <section className={compact ? 'pt-1 pb-5' : 'pt-4 pb-6'} aria-label={`Plan for ${snapshot.title}`}>
        <div className="flex flex-wrap items-start justify-between gap-x-4 gap-y-3">
          <div>
            <p className="flex flex-wrap gap-x-2.5 font-display text-body font-semibold text-ink-subtle">
              {meta.map((m, i) => (
                <span key={m} className="flex gap-x-2.5">
                  {i > 0 && <span aria-hidden>·</span>}
                  {m}
                </span>
              ))}
            </p>
          </div>
          <div className="flex flex-wrap items-center gap-2">
            {editing && form !== 'plan' && (
              <Button variant="quiet" className="h-9" onClick={() => setForm('plan')}>
                <Pencil size={14} aria-hidden /> Edit details
              </Button>
            )}
            <Button aria-pressed={editing} onClick={() => {
                setEditing((e) => !e)
                setForm(null)
              }}>
              {editing ? <Check size={15} aria-hidden /> : <Pencil size={14} aria-hidden />}
              {editing ? 'Done editing' : 'Edit plan'}
            </Button>
            {!replanning && !editing && <ReplanButton goalId={plan.goal_id} onClick={() => setReplanning(true)} />}
          </div>
        </div>
        {form === 'plan' && <PlanForm plan={plan} onDone={() => setForm(null)} />}
        {editing && <PlanAdvice goalId={plan.goal_id} />}
        {plan.summary && <p className="mt-4 max-w-[68ch] text-body text-ink-muted">{plan.summary}</p>}
        {replanning ? (
          <PlanWithAI goalId={plan.goal_id} replace onClose={() => setReplanning(false)} />
        ) : (
          <AiPlanProgress goalId={plan.goal_id} className="mt-3 max-w-[68ch]" />
        )}

        <div className={`mt-4 max-w-[560px] rounded-md md:mt-6 ${changed}`}>
          <p className="flex flex-wrap items-baseline gap-x-3 text-body text-ink-subtle">
            <span>
              <span className="numerals text-[1.5rem] font-extrabold text-ink">{minutes(plan.minutes_done)}</span>
              <span className="numerals"> of {minutes(plan.minutes_planned)} done</span>
            </span>
            {gained > 0 && <span className="numerals font-semibold text-success">{signedPct(gained)} coverage today</span>}
          </p>
          <div className="mt-2.5">
            <ProgressBar value={progress} label="Plan done" />
          </div>
        </div>
      </section>

      <ol className="pb-2" aria-label="Plan blocks">
        {plan.blocks.map((b, i) => (
          <BlockRow
            key={b.id}
            block={b}
            goalId={plan.goal_id}
            line={b.topic_id != null ? lines.get(b.topic_id) : undefined}
            first={i === 0}
            last={i === plan.blocks.length - 1}
            here={b.id === next}
            editing={editing}
            planId={plan.id}
          />
        ))}
      </ol>
      {editing && (
        <>
          {form === 'block' ? (
            <BlockForm planId={plan.id} goalId={plan.goal_id} onDone={() => setForm(null)} />
          ) : (
            <Button onClick={() => setForm('block')}>
              <Plus size={15} aria-hidden /> Add block
            </Button>
          )}
          <Candidates goalId={plan.goal_id} title="Add from your roadmap" />
        </>
      )}

      {!compact && (
      <div className="mt-8 max-w-[620px] border-t border-hairline pt-6">
        <p className="text-body-sm text-ink-subtle">
          {open === 0
            ? 'All blocks are ticked off. Tell your agent what you did so your coverage updates.'
            : `Ticking a block does not change coverage (${pct(snapshot.coverage_pct)} now). Your log at the end of the day does.`}
        </p>
        <AgentPhrase phrase="Log my day: <what you read, practised or built, and roughly how long>" />
      </div>
      )}
    </>
  )
}

/** Shown only when a model API is set up (the AI form handles the rest). */
function ReplanButton({ goalId, onClick }: { goalId: number; onClick: () => void }) {
  const status = useQuery({ queryKey: ['llm'], queryFn: api.llmStatus, staleTime: 60_000 })
  const running = useAiPlanJob(goalId)?.status === 'running'
  if (!status.data?.configured) return null
  return (
    <button
      type="button"
      onClick={onClick}
      disabled={running}
      className="inline-flex h-9 items-center gap-2 rounded-full border border-hairline-strong bg-surface-1 px-4 text-body-sm font-medium text-ink-muted transition-colors duration-150 hover:border-ink-subtle hover:text-ink disabled:cursor-not-allowed disabled:opacity-60 disabled:hover:border-hairline disabled:hover:text-ink-muted"
    >
      {running && <LoaderCircle size={14} className="animate-spin motion-reduce:animate-none" aria-hidden />}
      {running ? 'Replanning…' : 'Replan with AI'}
    </button>
  )
}

function BlockRow({
  block: b,
  goalId,
  line,
  first,
  last,
  here,
  editing,
  planId,
}: {
  block: PlanBlock
  goalId: number
  line: number | undefined
  first: boolean
  last: boolean
  here: boolean
  editing: boolean
  planId: number
}) {
  const [formOpen, setFormOpen] = useState(false)
  const queryClient = useQueryClient()
  const changed = useJustChanged(b.status)
  const key = ['plan', goalId]
  const [asking, setAsking] = useState(false) // a revise block asks how well you remembered
  const mutation = useMutation({
    mutationFn: ({ status, recall }: { status: BlockStatus; recall?: Recall }) => api.setBlockStatus(b.id, status, recall),
    onMutate: async ({ status }) => {
      await queryClient.cancelQueries({ queryKey: key })
      const previous = queryClient.getQueryData<DailyPlan | null>(key)
      if (previous) {
        const blocks = previous.blocks.map((x) => (x.id === b.id ? { ...x, status } : x))
        const done = blocks.filter((x) => x.status === 'done').reduce((sum, x) => sum + x.minutes, 0)
        queryClient.setQueryData(key, { ...previous, blocks, minutes_done: done })
      }
      return { previous }
    },
    onError: (_err, _status, context) => queryClient.setQueryData(key, context?.previous),
    onSuccess: () => setAsking(false),
    onSettled: () => {
      void queryClient.invalidateQueries({ queryKey: key })
      void queryClient.invalidateQueries({ queryKey: ['revisions'] })
    },
  })
  const done = b.status === 'done'
  const skipped = b.status === 'skipped'
  const color = lineColor(line)

  return (
    <li className={`relative grid grid-cols-[44px_1fr] gap-x-3 rounded-md md:grid-cols-[56px_44px_1fr_auto] ${changed}`}>
      {/* The time, like a timetable column. */}
      <span className="hidden pt-[13px] text-right numerals text-body font-bold text-ink md:block">{b.start}</span>

      {/* A quiet line joins the blocks; each block has a plain checkbox on it. */}
      <div className="relative flex justify-center">
        <span
          aria-hidden
          className="absolute w-[2px] bg-hairline-strong"
          style={{ top: first ? 24 : 0, bottom: last ? 'calc(100% - 24px)' : 0 }}
        />
        <button
          type="button"
          role="checkbox"
          aria-checked={done}
          aria-label={`${b.title}: ${done ? 'done' : 'mark done'}`}
          disabled={mutation.isPending}
          onClick={() =>
            !done && b.mode === 'revise' && b.topic_id != null && (b.mastery ?? 0) >= 1
              ? setAsking((x) => !x)
              : mutation.mutate({ status: done ? 'todo' : 'done' })
          }
          className="group/check relative z-10 mt-[9px] grid size-[30px] place-items-center rounded-md bg-canvas transition-transform duration-150 ease-out-quick active:scale-90"
        >
          <span
            className={`grid size-[22px] place-items-center rounded-[6px] border-2 transition-colors duration-150 ${
              done
                ? 'border-primary bg-primary text-on-primary'
                : `bg-surface-1 text-transparent group-hover/check:border-primary group-hover/check:text-ink-tertiary ${
                    skipped ? 'border-dashed border-ink-tertiary' : 'border-ink-subtle'
                  }`
            }`}
          >
            <Check size={14} strokeWidth={3} aria-hidden />
          </span>
        </button>
      </div>

      <div className="min-w-0 pt-[11px] pb-7 md:pr-4">
        <div className="flex flex-wrap items-center gap-x-2.5 gap-y-1.5">
          <h3
            className={`text-heading ${done || skipped ? 'text-ink-muted' : 'text-ink'}`}
          >
            {b.title}
          </h3>
          {here && (
            <span className="inline-flex h-6 items-center rounded-full bg-signal px-2.5 font-display text-caption font-extrabold text-on-signal">
              You are here
            </span>
          )}
          {skipped && (
            <span className="inline-flex h-6 items-center rounded-full border border-hairline-strong px-2.5 text-caption text-ink-subtle">
              Skipped
            </span>
          )}
        </div>
        {b.topic && (
          <p className="mt-2 flex flex-wrap items-center gap-2 text-body-sm text-ink-muted">
            <span className="flex min-w-0 items-start gap-2">
              {line != null && (
                <span className="pt-px">
                  <LineBullet index={line} size="sm" label={`Module ${line + 1}`} />
                </span>
              )}
              <span className="min-w-0">{b.topic}</span>
            </span>
            {b.mastery != null && <MasteryChip level={b.mastery} color={color} />}
          </p>
        )}
        {b.deliverable && (
          <p className="mt-2 text-body-sm text-ink-muted">
            <span className="font-semibold text-ink">Done when:</span> {b.deliverable}
          </p>
        )}
        {asking && (
          <div className="mt-3 rounded-md border border-hairline bg-surface-1 p-3">
            <p className="text-body-sm font-medium text-ink">How well did you remember it?</p>
            <p className="mt-0.5 text-caption text-ink-subtle">This sets when the topic comes back for revision.</p>
            <div className="mt-2 flex flex-wrap items-center gap-2">
              <RecallButtons
                label={`How well you remembered ${b.title}`}
                disabled={mutation.isPending}
                onPick={(recall) => mutation.mutate({ status: 'done', recall })}
              />
              <Button variant="quiet" onClick={() => setAsking(false)}>
                Cancel
              </Button>
            </div>
            <div className="mt-2">
              <FormError error={mutation.error} />
            </div>
          </div>
        )}
        {b.reason && <p className="mt-1 text-body-sm text-ink-subtle">{b.reason}</p>}
        <BlockDetail block={b} />
        {b.note && <p className="mt-1 text-body-sm text-ink-subtle">Note: {b.note}</p>}
        {editing && !formOpen && (
          <div className="mt-2">
            <RowControls
              name={b.title}
              first={first}
              last={last}
              onMove={(d) => api.moveBlock(b.id, d)}
              onRemove={() => api.removeBlock(b.id)}
            >
              <Button variant="quiet" onClick={() => setFormOpen(true)}>
                <Pencil size={14} aria-hidden /> Edit
              </Button>
            </RowControls>
          </div>
        )}
        {formOpen && <BlockForm planId={planId} goalId={goalId} block={b} onDone={() => setFormOpen(false)} />}
        <div className="mt-2 flex items-center gap-3 text-body-sm text-ink-subtle md:hidden">
          {b.start && <span className="numerals font-bold text-ink">{b.start}</span>}
          <span className="numerals font-semibold text-ink-muted">{minutes(b.minutes)}</span>
          <span>{MODE_LABEL[b.mode] ?? b.mode}</span>
          {!done && <SkipButton skipped={skipped} pending={mutation.isPending} onClick={() => mutation.mutate({ status: skipped ? 'todo' : 'skipped' })} />}
        </div>
      </div>

      <div className="hidden flex-col items-end gap-1 pt-[13px] text-right md:flex">
        <span className="numerals text-body font-bold text-ink-muted">{minutes(b.minutes)}</span>
        <span className="text-caption text-ink-subtle">{MODE_LABEL[b.mode] ?? b.mode}</span>
        {!done && <SkipButton skipped={skipped} pending={mutation.isPending} onClick={() => mutation.mutate({ status: skipped ? 'todo' : 'skipped' })} />}
      </div>
    </li>
  )
}

function SkipButton({ skipped, pending, onClick }: { skipped: boolean; pending: boolean; onClick: () => void }) {
  return (
    <button
      type="button"
      disabled={pending}
      onClick={onClick}
      className="-mr-1.5 h-7 rounded-sm px-1.5 text-caption text-ink-subtle underline-offset-2 transition-colors duration-150 hover:text-ink hover:underline"
    >
      {skipped ? 'Unskip' : 'Skip'}
    </button>
  )
}
