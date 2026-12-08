import { useMutation, useQuery, useQueryClient } from '@tanstack/react-query'
import { Check, LoaderCircle, Pencil, Plus } from 'lucide-react'
import { useMemo, useState } from 'react'
import { BlockDetail } from '../components/BlockDetail'
import { Button } from '../components/Form'
import { BlockForm, Candidates, PlanAdvice, PlanForm, StartPlan } from '../components/PlanEdit'
import { RowControls } from '../components/RoadmapEdit'
import { ScreenHeader } from '../components/Layout'
import { LineBullet } from '../components/LineBullet'
import { MasteryChip } from '../components/Mastery'
import { AiPlanProgress, PlanWithAI } from '../components/PlanWithAI'
import { ProgressBar } from '../components/ProgressBar'
import { AgentPhrase, EmptyState, ErrorState, SkeletonRows } from '../components/States'
import { api, type BlockStatus, type DailyPlan, type GoalSnapshot, type PlanBlock } from '../lib/api'
import { longDay, minutes, pct, signedPct } from '../lib/format'
import { useJustChanged, useSelectedGoal } from '../lib/hooks'
import { lineColor, topicLines } from '../lib/lines'
import { useAiPlanJob } from '../lib/useAiPlanJob'
import { GoalPicker } from './Roadmap'

const MODE_LABEL: Record<string, string> = {
  learn: 'Learn',
  practice: 'Practice',
  code: 'Code',
  project: 'Project',
  revise: 'Revise',
  mixed: 'Mixed',
}

export function TodayScreen() {
  const { goals, list, selected, select } = useSelectedGoal()
  const plan = useQuery({
    queryKey: ['plan', selected?.goal_id],
    queryFn: () => api.plan(selected!.goal_id),
    enabled: selected != null && selected.status === 'active',
  })

  return (
    <>
      <ScreenHeader title="Today">
        <GoalPicker list={list} selected={selected} select={select} />
      </ScreenHeader>
      <div className="max-w-[880px]">
        {goals.isPending ? (
          <SkeletonRows />
        ) : goals.isError ? (
          <ErrorState error={goals.error} onRetry={() => void goals.refetch()} />
        ) : !selected ? (
          <EmptyState
            title="No goal yet"
            body="Daily plans come from a goal's roadmap. Ask your agent to build one from the resources you want to learn from."
            phrase={'Use the build_roadmap prompt with these resources:\n- <link to a roadmap or course>'}
          />
        ) : selected.status !== 'active' ? (
          <EmptyState
            title="Approve the roadmap first"
            body={`“${selected.title}” is still a draft. Your agent can plan days once you approve it.`}
            phrase="The roadmap looks good. Approve and activate it."
          />
        ) : plan.isPending ? (
          <SkeletonRows />
        ) : plan.isError ? (
          <ErrorState error={plan.error} onRetry={() => void plan.refetch()} />
        ) : plan.data == null ? (
          <>
            <p className="pt-8 font-display text-body-sm font-semibold text-ink-subtle">{longDay(selected.today.day)}</p>
            <div className="max-w-[56ch] pt-3">
              <h2 className="text-title text-ink">No plan for today yet</h2>
              <p className="mt-1.5 text-body text-ink-subtle">
                A plan is built from your progress, the topics you skipped or got stuck on, and the hours you have.
              </p>
            </div>
            <PlanWithAI goalId={selected.goal_id} replace={false} />
            <Candidates goalId={selected.goal_id} title="Or pick topics yourself" />
            <div className="pt-4">
              <StartPlan goalId={selected.goal_id} />
            </div>
            <div className="max-w-[620px] pt-8 pb-10">
              <p className="text-body-sm text-ink-subtle">Or ask your agent:</p>
              <AgentPhrase phrase="Plan my day: 2 hours this evening, practice mode." />
            </div>
          </>
        ) : (
          <PlanView plan={plan.data} snapshot={selected} />
        )}
      </div>
    </>
  )
}

function PlanView({ plan, snapshot }: { plan: DailyPlan; snapshot: GoalSnapshot }) {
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
      <section className="pt-5 pb-6 md:pt-8 md:pb-8" aria-labelledby="plan-day">
        <div className="flex flex-wrap items-start justify-between gap-x-4 gap-y-3">
          <div>
            <h2 id="plan-day" className="text-[2rem] leading-[1.05] font-extrabold tracking-[-0.03em] text-ink md:text-display">
              {longDay(plan.day)}
            </h2>
            <p className="mt-2 flex flex-wrap gap-x-2.5 font-display text-body font-semibold text-ink-subtle">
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

      <div className="mt-8 max-w-[620px] border-t border-hairline pt-6">
        <p className="text-body-sm text-ink-subtle">
          {open === 0
            ? 'All blocks are ticked off. Tell your agent what you did so your coverage updates.'
            : `Ticking a block does not change coverage (${pct(snapshot.coverage_pct)} now). Your log at the end of the day does.`}
        </p>
        <AgentPhrase phrase="Log my day: <what you read, practised or built, and roughly how long>" />
      </div>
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
  const mutation = useMutation({
    mutationFn: (status: BlockStatus) => api.setBlockStatus(b.id, status),
    onMutate: async (status) => {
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
    onSettled: () => void queryClient.invalidateQueries({ queryKey: key }),
  })
  const done = b.status === 'done'
  const skipped = b.status === 'skipped'
  const color = lineColor(line)

  return (
    <li className={`relative grid grid-cols-[44px_1fr] gap-x-3 rounded-md md:grid-cols-[56px_44px_1fr_auto] ${changed}`}>
      {/* The time, like a timetable column. */}
      <span className="hidden pt-[13px] text-right numerals text-body font-bold text-ink md:block">{b.start}</span>

      {/* The line runs through every stop; each segment takes the colour of its module. */}
      <div className="relative flex justify-center">
        <span
          aria-hidden
          className={`absolute w-[6px] ${skipped ? 'opacity-40' : ''}`}
          style={{ backgroundColor: color, top: first ? 22 : 0, bottom: last ? 'calc(100% - 22px)' : 0 }}
        />
        {/* The station is the checkbox: tick it to fill it. */}
        <button
          type="button"
          role="checkbox"
          aria-checked={done}
          aria-label={`${b.title}: ${done ? 'done' : 'mark done'}`}
          disabled={mutation.isPending}
          onClick={() => mutation.mutate(done ? 'todo' : 'done')}
          className={`group/station relative z-10 mt-[7px] grid size-[30px] place-items-center rounded-full border-[5px] transition-[background-color,transform] duration-200 ease-out-quick active:scale-90 ${
            done ? 'text-on-line' : 'bg-surface-1 text-transparent hover:text-ink-tertiary'
          } ${here ? 'ring-4 ring-signal' : ''}`}
          style={{ borderColor: color, ...(done ? { backgroundColor: color } : {}) }}
        >
          <Check size={14} strokeWidth={3.25} aria-hidden />
        </button>
      </div>

      <div className="min-w-0 pt-[11px] pb-7 md:pr-4">
        <div className="flex flex-wrap items-center gap-x-2.5 gap-y-1.5">
          <h3
            className={`text-heading ${done || skipped ? 'text-ink-subtle line-through decoration-ink-tertiary decoration-2' : 'text-ink'}`}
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
          {!done && <SkipButton skipped={skipped} pending={mutation.isPending} onClick={() => mutation.mutate(skipped ? 'todo' : 'skipped')} />}
        </div>
      </div>

      <div className="hidden flex-col items-end gap-1 pt-[13px] text-right md:flex">
        <span className="numerals text-body font-bold text-ink-muted">{minutes(b.minutes)}</span>
        <span className="text-caption text-ink-subtle">{MODE_LABEL[b.mode] ?? b.mode}</span>
        {!done && <SkipButton skipped={skipped} pending={mutation.isPending} onClick={() => mutation.mutate(skipped ? 'todo' : 'skipped')} />}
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
