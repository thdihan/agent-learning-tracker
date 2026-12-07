import { useMutation, useQuery, useQueryClient } from '@tanstack/react-query'
import { Check, LoaderCircle } from 'lucide-react'
import { useState } from 'react'
import { BlockDetail } from '../components/BlockDetail'
import { ScreenHeader } from '../components/Layout'
import { MasteryChip } from '../components/Mastery'
import { AiPlanProgress, PlanWithAI } from '../components/PlanWithAI'
import { ProgressBar } from '../components/ProgressBar'
import { AgentPhrase, EmptyState, ErrorState, SkeletonRows } from '../components/States'
import { api, type BlockStatus, type DailyPlan, type GoalSnapshot, type PlanBlock } from '../lib/api'
import { longDay, minutes, pct, signedPct } from '../lib/format'
import { useJustChanged, useSelectedGoal } from '../lib/hooks'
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
            <p className="pt-6 text-body-sm text-ink-subtle">{longDay(selected.today.day)}</p>
            <div className="max-w-[56ch] pt-10">
              <h2 className="text-heading text-ink">No plan for today</h2>
              <p className="mt-1.5 text-body text-ink-subtle">
                A plan is built from your progress, the topics you skipped or got stuck on, and the hours you have.
              </p>
            </div>
            <PlanWithAI goalId={selected.goal_id} replace={false} />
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
  const meta = [minutes(Math.round(plan.hours * 60)), plan.window, MODE_LABEL[plan.mode] ?? plan.mode, plan.level].filter(Boolean)
  const open = plan.blocks.filter((b) => b.status === 'todo').length
  const gained = snapshot.today.coverage_delta_pct
  const [replanning, setReplanning] = useState(false)

  return (
    <>
      <section className="pt-8 pb-6" aria-labelledby="plan-day">
        <div className="flex flex-wrap items-baseline justify-between gap-x-4 gap-y-2">
          <h2 id="plan-day" className="text-heading text-ink">
            {longDay(plan.day)}
          </h2>
          {!replanning && <ReplanButton goalId={plan.goal_id} onClick={() => setReplanning(true)} />}
        </div>
        <p className="mt-1 text-body-sm text-ink-subtle">{meta.join(' · ')}</p>
        {plan.summary && <p className="mt-3 max-w-[68ch] text-body text-ink-muted">{plan.summary}</p>}
        {replanning ? (
          <PlanWithAI goalId={plan.goal_id} replace onClose={() => setReplanning(false)} />
        ) : (
          <AiPlanProgress goalId={plan.goal_id} className="mt-3 max-w-[68ch]" />
        )}

        <div className={`mt-5 max-w-[520px] rounded-sm ${changed}`}>
          <p className="flex flex-wrap items-baseline gap-x-3 text-body text-ink-subtle tabular">
            <span>
              <span className="text-ink">{minutes(plan.minutes_done)}</span> of {minutes(plan.minutes_planned)} done
            </span>
            {gained > 0 && <span className="text-success">{signedPct(gained)} coverage today</span>}
          </p>
          <div className="mt-2">
            <ProgressBar value={progress} label="Plan done" />
          </div>
        </div>
      </section>

      <ol className="border-t border-hairline" aria-label="Plan blocks">
        {plan.blocks.map((b) => (
          <BlockRow key={b.id} block={b} goalId={plan.goal_id} />
        ))}
      </ol>

      <div className="mt-8 max-w-[620px]">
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
      className="inline-flex h-8 items-center gap-2 rounded-md border border-hairline px-3 text-body-sm text-ink-muted transition-colors duration-150 hover:border-hairline-strong hover:text-ink disabled:cursor-not-allowed disabled:opacity-60 disabled:hover:border-hairline disabled:hover:text-ink-muted"
    >
      {running && <LoaderCircle size={14} className="animate-spin motion-reduce:animate-none" aria-hidden />}
      {running ? 'Replanning…' : 'Replan with AI'}
    </button>
  )
}

function BlockRow({ block: b, goalId }: { block: PlanBlock; goalId: number }) {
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

  return (
    <li className={`grid grid-cols-[28px_1fr_auto] gap-x-3 border-b border-hairline py-4 md:grid-cols-[28px_52px_1fr_auto] ${changed}`}>
      <button
        type="button"
        role="checkbox"
        aria-checked={done}
        aria-label={`${b.title}: ${done ? 'done' : 'mark done'}`}
        disabled={mutation.isPending}
        onClick={() => mutation.mutate(done ? 'todo' : 'done')}
        className={`mt-0.5 flex size-5 items-center justify-center rounded-xs border transition-colors duration-150 ${
          done ? 'border-primary bg-primary text-on-primary' : 'border-hairline-strong hover:border-ink-subtle'
        }`}
      >
        {done && <Check size={14} strokeWidth={2.5} aria-hidden />}
      </button>

      <span className="hidden pt-px text-body-sm text-ink-subtle tabular md:block">{b.start}</span>

      <div className="min-w-0">
        <p className="text-body">
          {b.start && <span className="mr-2 text-body-sm text-ink-subtle tabular md:hidden">{b.start}</span>}
          <span className={done || skipped ? 'text-ink-subtle line-through decoration-ink-tertiary' : 'text-ink'}>{b.title}</span>
          {skipped && <span className="ml-2 text-caption text-ink-subtle">Skipped</span>}
        </p>
        {b.topic && (
          <p className="mt-1 flex flex-wrap items-center gap-x-2 text-body-sm text-ink-subtle">
            <span className="truncate">{b.topic}</span>
            {b.mastery != null && <MasteryChip level={b.mastery} />}
          </p>
        )}
        {b.deliverable && (
          <p className="mt-1 text-body-sm text-ink-muted">
            <span className="text-ink-subtle">Done when:</span> {b.deliverable}
          </p>
        )}
        {b.reason && <p className="mt-1 text-caption text-ink-subtle">{b.reason}</p>}
        <BlockDetail block={b} />
        {b.note && <p className="mt-1 text-body-sm text-ink-subtle">Note: {b.note}</p>}
      </div>

      <div className="flex flex-col items-end gap-1 text-right">
        <span className="text-body-sm text-ink-muted tabular">{minutes(b.minutes)}</span>
        <span className="text-caption text-ink-subtle">{MODE_LABEL[b.mode] ?? b.mode}</span>
        {!done && (
          <button
            type="button"
            disabled={mutation.isPending}
            onClick={() => mutation.mutate(skipped ? 'todo' : 'skipped')}
            className="-mr-1.5 mt-0.5 h-7 rounded-xs px-1.5 text-caption text-ink-subtle underline-offset-2 transition-colors duration-150 hover:text-ink hover:underline"
          >
            {skipped ? 'Unskip' : 'Skip'}
          </button>
        )}
      </div>
    </li>
  )
}
