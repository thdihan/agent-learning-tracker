import { useQuery } from '@tanstack/react-query'
import { CalendarCheck, CalendarPlus, Plus, X } from 'lucide-react'
import { type FormEvent, type ReactNode, useId, useState } from 'react'
import { Link } from 'react-router-dom'
import {
  api,
  type BlockFields,
  type DailyPlan,
  type GoalTree,
  type PlanBlock,
  type PlanFields,
} from '../lib/api'
import { hours } from '../lib/format'
import { MODES } from '../lib/planModes'
import { lineColor, topicLines } from '../lib/lines'
import { cleanList } from '../lib/text'
import { useWrite } from '../lib/useWrite'
import { Button, Field, FormError, IconButton, ListEditor, Select, TextArea, TextInput, Warnings } from './Form'
import { MasteryChip } from './Mastery'

/** The learner's own plan edits: add topics from the roadmap, write and change blocks. */


const CONTROL =
  'mt-1.5 h-9 w-full rounded-md border border-hairline-strong bg-surface-1 px-3 text-body text-ink hover:border-ink-subtle focus:border-primary'

function Shell({
  title,
  submitLabel,
  onSubmit,
  onCancel,
  pending,
  error,
  children,
}: {
  title: string
  submitLabel: string
  onSubmit: () => void
  onCancel: () => void
  pending: boolean
  error: Error | null
  children: ReactNode
}) {
  return (
    <form
      className="my-3 max-w-[720px] space-y-4 rounded-lg border border-hairline-strong bg-surface-1 p-5"
      onSubmit={(e: FormEvent) => {
        e.preventDefault()
        onSubmit()
      }}
      onKeyDown={(e) => e.key === 'Escape' && onCancel()}
    >
      <h3 className="font-display text-body font-bold text-ink">{title}</h3>
      {children}
      <FormError error={error} />
      <div className="flex flex-wrap gap-2">
        <Button type="submit" variant="primary" disabled={pending}>
          {pending ? 'Saving…' : submitLabel}
        </Button>
        <Button variant="quiet" className="h-9" onClick={onCancel}>
          Cancel
        </Button>
      </div>
    </form>
  )
}

// --- from the roadmap ------------------------------------------------------------------------

/** One roadmap topic straight into today's plan. Shows where it is once it is there. */
export function AddToToday({
  goalId,
  topicId,
  inPlan,
  compact = false,
  title = '',
}: {
  goalId: number
  topicId: number
  inPlan: boolean
  /** An icon on the roadmap, where every topic has one. */
  compact?: boolean
  title?: string
}) {
  const add = useWrite(() => api.addTopicToday(goalId, topicId))
  if (compact)
    return inPlan ? (
      <Link
        to={`/?goal=${goalId}`}
        className="grid size-7 shrink-0 place-items-center rounded-sm text-primary-hover transition-colors duration-150 hover:bg-surface-2 hover:text-ink"
        aria-label={`${title} is in today's plan: open it`}
        title="In today's plan"
      >
        <CalendarCheck size={15} aria-hidden />
      </Link>
    ) : (
      <span className="relative inline-flex">
        <IconButton
          label={`Add ${title} to today's plan`}
          className="size-7 hover:text-primary-hover"
          disabled={add.isPending}
          onClick={() => add.mutate(undefined)}
        >
          <CalendarPlus size={15} aria-hidden />
        </IconButton>
        {add.error && (
          <span className="absolute top-full right-0 z-20 mt-1 w-56 rounded-md bg-surface-1 p-2 text-right shadow-sm">
            <FormError error={add.error} />
          </span>
        )}
      </span>
    )
  if (inPlan)
    return (
      <Link
        to={`/?goal=${goalId}`}
        className="inline-flex h-7 items-center gap-1.5 rounded-sm px-1.5 text-body-sm text-ink-subtle transition-colors duration-150 hover:bg-surface-2 hover:text-ink"
      >
        <CalendarCheck size={14} aria-hidden /> In today's plan
      </Link>
    )
  return (
    <span className="inline-flex flex-wrap items-center gap-2">
      <Button
        variant="quiet"
        className="h-7 text-primary-hover"
        disabled={add.isPending}
        onClick={() => add.mutate(undefined)}
      >
        <CalendarPlus size={14} aria-hidden /> {add.isPending ? 'Adding…' : 'Add to today'}
      </Button>
      <FormError error={add.error} />
    </span>
  )
}

/** The next unfinished topics on the roadmap, each one a click from today's plan. */
export function Candidates({ goalId, title = 'Up next on your roadmap' }: { goalId: number; title?: string }) {
  const list = useQuery({ queryKey: ['candidates', goalId], queryFn: () => api.planCandidates(goalId) })
  const tree = useQuery({ queryKey: ['tree', goalId], queryFn: () => api.tree(goalId) })
  const headingId = useId()
  if (!list.data?.length) return null
  const lineOf = topicLines(tree.data)
  return (
    <section className="max-w-[720px] pt-8" aria-labelledby={headingId}>
      <h3 id={headingId} className="font-display text-heading text-ink">
        {title}
      </h3>
      <p className="mt-1 text-body-sm text-ink-subtle">
        Each topic fits one day. Adding one fills in a block from what the topic says; edit it after.
      </p>
      <ul className="mt-3 divide-y divide-hairline rounded-lg border border-hairline bg-surface-1">
        {list.data.map((c) => (
          <li key={c.topic_id} className="flex flex-wrap items-center gap-x-3 gap-y-1.5 px-4 py-3">
            <span className="min-w-0 flex-1">
              <span className="block text-body text-ink">{c.title}</span>
              {c.path && <span className="block text-body-sm text-ink-subtle">{c.path}</span>}
            </span>
            <MasteryChip level={c.mastery} color={lineColor(lineOf.get(c.topic_id))} />
            <span className="w-12 text-right numerals text-body-sm text-ink-subtle">{hours(c.est_hours)}</span>
            <AddToToday goalId={goalId} topicId={c.topic_id} inPlan={false} />
          </li>
        ))}
      </ul>
    </section>
  )
}

// --- the plan --------------------------------------------------------------------------------

export function StartPlan({ goalId }: { goalId: number }) {
  const start = useWrite(() => api.startPlan(goalId))
  return (
    <span className="inline-flex flex-wrap items-center gap-2">
      <Button disabled={start.isPending} onClick={() => start.mutate(undefined)}>
        <Plus size={15} aria-hidden /> Start an empty plan
      </Button>
      <FormError error={start.error} />
    </span>
  )
}

export function PlanForm({ plan, onDone }: { plan: DailyPlan; onDone: () => void }) {
  const [f, setF] = useState<PlanFields>({
    hours: plan.hours,
    mode: plan.mode,
    window: plan.window ?? '',
    summary: plan.summary ?? '',
  })
  const write = useWrite((body: PlanFields) => api.updatePlan(plan.id, body), onDone)
  return (
    <Shell
      title="Edit today's plan"
      submitLabel="Save plan"
      onSubmit={() => write.mutate(f)}
      onCancel={onDone}
      pending={write.isPending}
      error={write.error}
    >
      <div className="grid gap-4 sm:grid-cols-3">
        <TextInput
          label="Hours today"
          type="number"
          required
          min={0.25}
          max={16}
          step={0.25}
          value={f.hours}
          onChange={(e) => setF({ ...f, hours: Number(e.target.value) })}
        />
        <TextInput
          label="When"
          value={f.window}
          placeholder="19:00-21:00"
          onChange={(e) => setF({ ...f, window: e.target.value })}
        />
        <Select label="Focus" value={f.mode} options={MODES} onChange={(mode) => setF({ ...f, mode })} />
      </div>
      <TextArea
        label="Summary"
        value={f.summary}
        onChange={(e) => setF({ ...f, summary: e.target.value })}
        hint="What today is about, in a line or two."
      />
    </Shell>
  )
}

/** Today's blocks against an agent's rules: advice, never a refusal. */
export function PlanAdvice({ goalId }: { goalId: number }) {
  const warnings = useQuery({ queryKey: ['planWarnings', goalId], queryFn: () => api.planWarnings(goalId) })
  if (!warnings.data?.length) return null
  return (
    <div className="mt-4 max-w-[620px] rounded-md border border-warning/30 bg-surface-1 p-4">
      <p className="text-body-sm text-ink">Worth a look before you start:</p>
      <div className="mt-1.5">
        <Warnings items={warnings.data} />
      </div>
    </div>
  )
}

// --- blocks ----------------------------------------------------------------------------------

const toFields = (b?: PlanBlock): BlockFields => ({
  title: b?.title ?? '',
  minutes: b?.minutes ?? 30,
  mode: b?.mode ?? 'learn',
  topic_id: b?.topic_id ?? null,
  deliverable: b?.deliverable ?? '',
  start: b?.start ?? '',
  reason: b?.reason ?? '',
  steps: b?.steps ?? [],
  sources: (b?.sources ?? []).map(({ title, url, note, resource_id, section }) => ({
    title,
    url: url ?? '',
    note: note ?? '',
    ...(resource_id != null ? { resource_id, section } : {}),
  })),
})

function TopicSelect({
  tree,
  value,
  onChange,
}: {
  tree: GoalTree | undefined
  value: number | null
  onChange: (id: number | null) => void
}) {
  const id = useId()
  return (
    <Field label="Roadmap topic" id={id} hint="Optional. Logs about this block count towards it.">
      <select
        id={id}
        value={value ?? ''}
        onChange={(e) => onChange(e.target.value ? Number(e.target.value) : null)}
        className={CONTROL}
      >
        <option value="">None</option>
        {tree?.modules.map((m) => (
          <optgroup key={m.id} label={m.title}>
            {m.topics.flatMap((t) =>
              t.subtopics.length
                ? t.subtopics.map((sub) => (
                    <option key={sub.id} value={sub.id}>
                      {t.title} › {sub.title}
                    </option>
                  ))
                : [
                    <option key={t.id} value={t.id}>
                      {t.title}
                    </option>,
                  ],
            )}
          </optgroup>
        ))}
      </select>
    </Field>
  )
}

function SourcesEditor({
  items,
  onChange,
}: {
  items: BlockFields['sources']
  onChange: (items: BlockFields['sources']) => void
}) {
  const set = (i: number, patch: Partial<BlockFields['sources'][number]>) =>
    onChange(items.map((x, j) => (j === i ? { ...x, ...patch } : x)))
  return (
    <fieldset className="min-w-0">
      <legend className="text-body-sm font-medium text-ink">What to use</legend>
      <p className="mt-0.5 text-caption text-ink-subtle">A book part, a video with timestamps, a docs page.</p>
      <ol className="mt-1.5 space-y-3">
        {items.map((src, i) => (
          <li key={i} className="grid gap-2 sm:grid-cols-[1fr_1fr_auto] sm:items-end">
            <TextInput
              label={`Source ${i + 1}`}
              required
              value={src.title}
              placeholder="Docker Deep Dive, ch. 8"
              onChange={(e) => set(i, { title: e.target.value })}
            />
            <TextInput
              label="Which part, or a link"
              value={src.url || src.note || ''}
              placeholder="pages 40-55, or https://…"
              onChange={(e) =>
                /^https?:\/\//.test(e.target.value)
                  ? set(i, { url: e.target.value, note: '' })
                  : set(i, { note: e.target.value, url: '' })
              }
            />
            <IconButton label={`Remove source ${i + 1}`} onClick={() => onChange(items.filter((_, j) => j !== i))}>
              <X size={15} aria-hidden />
            </IconButton>
          </li>
        ))}
      </ol>
      <Button variant="quiet" className="mt-1" onClick={() => onChange([...items, { title: '', url: '', note: '' }])}>
        <Plus size={14} aria-hidden /> Add source
      </Button>
    </fieldset>
  )
}

export function BlockForm({
  planId,
  goalId,
  block,
  onDone,
}: {
  planId: number
  goalId: number
  block?: PlanBlock
  onDone: () => void
}) {
  const tree = useQuery({ queryKey: ['tree', goalId], queryFn: () => api.tree(goalId) })
  const [f, setF] = useState<BlockFields>(() => toFields(block))
  const write = useWrite(
    (body: BlockFields) => (block ? api.updateBlock(block.id, body) : api.addBlock(planId, body)),
    onDone,
  )
  const save = () =>
    write.mutate({
      ...f,
      title: f.title.trim(),
      steps: cleanList(f.steps),
      sources: f.sources.filter((x) => x.title.trim()),
    })
  return (
    <Shell
      title={block ? `Edit “${block.title}”` : 'New block'}
      submitLabel={block ? 'Save block' : 'Add block'}
      onSubmit={save}
      onCancel={onDone}
      pending={write.isPending}
      error={write.error}
    >
      <TextInput
        label="What to do"
        required
        value={f.title}
        onChange={(e) => setF({ ...f, title: e.target.value })}
        placeholder="Build a two-container bridge network"
        autoFocus
      />
      <div className="grid gap-4 sm:grid-cols-3">
        <TextInput
          label="Minutes"
          type="number"
          required
          min={5}
          max={480}
          step={5}
          value={f.minutes}
          onChange={(e) => setF({ ...f, minutes: Number(e.target.value) })}
        />
        <Select label="Mode" value={f.mode} options={MODES} onChange={(mode) => setF({ ...f, mode })} />
        <TextInput
          label="Start"
          type="time"
          value={f.start}
          onChange={(e) => setF({ ...f, start: e.target.value })}
          hint="Optional"
        />
      </div>
      <TopicSelect tree={tree.data} value={f.topic_id} onChange={(topic_id) => setF({ ...f, topic_id })} />
      <TextInput
        label="Done when"
        value={f.deliverable}
        onChange={(e) => setF({ ...f, deliverable: e.target.value })}
        placeholder="Two containers talk over a user-defined network"
      />
      <ListEditor
        label="Steps"
        items={f.steps}
        onChange={(steps) => setF({ ...f, steps })}
        addLabel="Add step"
        numbered
        hint="In order, each specific enough to start on."
      />
      <SourcesEditor items={f.sources} onChange={(sources) => setF({ ...f, sources })} />
      <TextInput label="Why this block" value={f.reason} onChange={(e) => setF({ ...f, reason: e.target.value })} />
    </Shell>
  )
}
