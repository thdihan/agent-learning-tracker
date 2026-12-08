import { useMutation, useQuery, useQueryClient } from '@tanstack/react-query'
import { LoaderCircle } from 'lucide-react'
import { useEffect, useId, useState } from 'react'
import { api, type AiPlanJob, type PlanModeChoice } from '../lib/api'
import { useAiPlanJob } from '../lib/useAiPlanJob'

const MODES: { value: PlanModeChoice; label: string }[] = [
  { value: 'mixed', label: 'Mixed' },
  { value: 'learn', label: 'Learn' },
  { value: 'practice', label: 'Practice' },
  { value: 'code', label: 'Code' },
  { value: 'project', label: 'Project' },
  { value: 'revise', label: 'Revise' },
]

const field =
  'mt-1.5 h-9 w-full rounded-md border border-hairline bg-canvas px-3 text-body text-ink placeholder:text-ink-subtle hover:border-hairline-strong disabled:opacity-60'

/**
 * Ask the configured model API to plan today, the way the agent would (same skill, same rules).
 * The model works in the background on the server, so the learner can leave this screen.
 */
export function PlanWithAI({ goalId, replace, onClose }: { goalId: number; replace: boolean; onClose?: () => void }) {
  const id = useId()
  const queryClient = useQueryClient()
  const status = useQuery({ queryKey: ['llm'], queryFn: api.llmStatus, staleTime: 60_000 })
  const profile = useQuery({ queryKey: ['profile'], queryFn: api.profile, staleTime: 60_000 })
  const job = useAiPlanJob(goalId)
  const [hours, setHours] = useState<string>('')
  const [window, setWindow] = useState<string | null>(null)
  const [mode, setMode] = useState<PlanModeChoice | null>(null)
  const [focus, setFocus] = useState('')

  const p = profile.data
  const defaultMode = (p?.preferred_modes?.[0] as PlanModeChoice | undefined) ?? 'mixed'
  // A new plan takes what other roadmaps' plans leave of the day; a replan keeps the full day.
  const day = useQuery({ queryKey: ['day'], queryFn: api.day })
  const left = day.data && day.data.hours_left >= 0.25 ? day.data.hours_left : null
  const defaultHours = (!replace && left) || (p?.default_hours ?? 2)
  const hoursValue = hours === '' ? defaultHours : Number(hours)

  const mutation = useMutation({
    mutationFn: () =>
      api.planWithAI(goalId, {
        hours: hoursValue,
        window: window ?? p?.preferred_window ?? '',
        mode: mode ?? (MODES.some((m) => m.value === defaultMode) ? defaultMode : 'mixed'),
        focus,
        replace,
      }),
    onSuccess: (started: AiPlanJob) => {
      queryClient.setQueryData(['ai-plan', goalId], started)
      onClose?.() // replanning: the plan screen shows the progress line instead of the form
    },
  })

  if (status.isPending) return null
  if (!status.data?.configured) {
    return replace ? null : (
      <p className="mt-6 max-w-[62ch] text-body-sm text-ink-subtle">
        To plan here without an agent, connect a model API: set <code className="text-ink-muted">LT_LLM_BASE_URL</code> and{' '}
        <code className="text-ink-muted">LT_LLM_API_KEY</code> in <code className="text-ink-muted">.env</code> and restart. The
        README explains how.
      </p>
    )
  }

  const busy = mutation.isPending || job?.status === 'running'
  const validHours = hoursValue > 0 && hoursValue <= 16

  return (
    <section className="mt-6 max-w-[620px] rounded-md border border-hairline bg-surface-1 p-5" aria-labelledby={`${id}-title`}>
      <h3 id={`${id}-title`} className="text-body font-medium text-ink">
        {replace ? 'Replan today with AI' : 'Plan with AI'}
      </h3>
      <p className="mt-1 text-body-sm text-ink-subtle">
        Your model API (<span className="text-ink-muted">{status.data.model}</span>) reads your next topics and their
        sources, then writes blocks with steps and sources, the way your agent would. It works in the background, so you can
        keep using the app.
        {replace && ' This replaces today’s plan, including blocks you ticked.'}
      </p>
      <form
        className="mt-4 grid grid-cols-2 gap-x-3 gap-y-3 sm:grid-cols-[96px_1fr_140px]"
        onSubmit={(e) => {
          e.preventDefault()
          if (validHours && !busy) mutation.mutate()
        }}
      >
        <div>
          <label htmlFor={`${id}-hours`} className="block text-body-sm text-ink-subtle">
            Hours
          </label>
          <input
            id={`${id}-hours`}
            type="number"
            inputMode="decimal"
            min={0.5}
            max={16}
            step={0.5}
            value={hours === '' ? String(defaultHours) : hours}
            onChange={(e) => setHours(e.target.value)}
            disabled={busy}
            className={`${field} tabular`}
          />
        </div>
        <div className="order-3 col-span-2 sm:order-none sm:col-span-1">
          <label htmlFor={`${id}-window`} className="block text-body-sm text-ink-subtle">
            Time window <span className="text-ink-subtle">(optional)</span>
          </label>
          <input
            id={`${id}-window`}
            value={window ?? p?.preferred_window ?? ''}
            onChange={(e) => setWindow(e.target.value)}
            placeholder="e.g. 19:00-21:00"
            autoComplete="off"
            disabled={busy}
            className={field}
          />
        </div>
        <div>
          <label htmlFor={`${id}-mode`} className="block text-body-sm text-ink-subtle">
            Mode
          </label>
          <select
            id={`${id}-mode`}
            value={mode ?? defaultMode}
            onChange={(e) => setMode(e.target.value as PlanModeChoice)}
            disabled={busy}
            className={field}
          >
            {MODES.map((m) => (
              <option key={m.value} value={m.value}>
                {m.label}
              </option>
            ))}
          </select>
        </div>
        <div className="order-4 col-span-2 sm:col-span-3">
          <label htmlFor={`${id}-focus`} className="block text-body-sm text-ink-subtle">
            Anything to focus on? <span className="text-ink-subtle">(optional)</span>
          </label>
          <input
            id={`${id}-focus`}
            value={focus}
            onChange={(e) => setFocus(e.target.value)}
            placeholder="e.g. more hands-on practice, finish generators"
            maxLength={500}
            autoComplete="off"
            disabled={busy}
            className={field}
          />
        </div>
        <div className="order-5 col-span-2 flex flex-wrap items-center gap-3 pt-1 sm:col-span-3">
          <button
            type="submit"
            disabled={busy || !validHours}
            className="inline-flex h-8 items-center gap-2 rounded-md bg-primary px-3 text-body-sm font-medium text-on-primary transition-colors duration-150 hover:bg-primary-hover disabled:cursor-not-allowed disabled:opacity-60"
          >
            {busy && <LoaderCircle size={14} className="animate-spin motion-reduce:animate-none" aria-hidden />}
            {busy ? 'Generating…' : replace ? 'Replace plan' : 'Plan with AI'}
          </button>
          {onClose && !busy && (
            <button
              type="button"
              onClick={onClose}
              className="h-8 rounded-md border border-hairline px-3 text-body-sm text-ink-muted transition-colors duration-150 hover:border-hairline-strong hover:text-ink"
            >
              Cancel
            </button>
          )}
        </div>
      </form>
      {mutation.isError ? (
        <p role="alert" className="mt-3 text-body-sm text-danger">
          {mutation.error.message}
        </p>
      ) : (
        <AiPlanProgress goalId={goalId} className="mt-3" />
      )}
    </section>
  )
}

/** "Making your plan in the background" while the job runs; its error once it failed. */
export function AiPlanProgress({ goalId, className = '' }: { goalId: number; className?: string }) {
  const job = useAiPlanJob(goalId)
  const running = job?.status === 'running'
  const elapsed = useElapsed(running ? job.started_at : null)
  const [dismissed, setDismissed] = useState<string | null>(null)

  if (job && running) {
    return (
      <p className={`text-body-sm text-ink-subtle tabular ${className}`} role="status">
        {job.replace ? 'Making a new plan' : 'Making your plan'} in the background · {elapsed}s. Keep using the app; it
        appears here when it’s ready.
      </p>
    )
  }
  if (job?.status === 'failed' && dismissed !== job.started_at) {
    return (
      <div role="alert" className={`flex items-start gap-3 text-body-sm ${className}`}>
        <p className="flex-1 text-danger">Plan with AI failed: {job.error}</p>
        <button
          type="button"
          onClick={() => setDismissed(job.started_at)}
          className="-mt-0.5 h-7 shrink-0 rounded-xs px-1.5 text-caption text-ink-subtle underline-offset-2 transition-colors duration-150 hover:text-ink hover:underline"
        >
          Dismiss
        </button>
      </div>
    )
  }
  return null
}

function useElapsed(since: string | null): number {
  const [now, setNow] = useState(() => Date.now())
  useEffect(() => {
    if (!since) return
    const timer = setInterval(() => setNow(Date.now()), 1000)
    return () => clearInterval(timer)
  }, [since])
  return since ? Math.max(0, Math.round((now - Date.parse(since)) / 1000)) : 0
}
