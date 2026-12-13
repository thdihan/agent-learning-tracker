import { ArrowDown, ArrowUp, Plus, Scissors, Trash2, X } from 'lucide-react'
import { type FormEvent, type ReactNode, useState } from 'react'
import { api, type GoalFields, type ModuleFields, type SectionFields, type TopicFields, type TopicNode } from '../lib/api'
import { hours } from '../lib/format'
import { emptyTopic, proposeSplit, topicFields, useRoadmapEdit } from '../lib/roadmapEdit'
import { cleanList } from '../lib/text'
import { useWrite } from '../lib/useWrite'
import { Button, FormError, IconButton, ListEditor, TextArea, TextInput } from './Form'

/** The learner's own roadmap edits: forms that open in place, save through the API, and can be undone. */

const TINT = 'rounded-md bg-surface-2/70 p-4'

function FormShell({
  title,
  onSubmit,
  onCancel,
  pending,
  error,
  submitLabel,
  children,
  tinted = true,
}: {
  title: string
  onSubmit: () => void
  onCancel: () => void
  pending: boolean
  error: Error | null
  submitLabel: string
  children: ReactNode
  tinted?: boolean
}) {
  return (
    <form
      className={`${tinted ? TINT : 'rounded-lg border border-hairline-strong bg-surface-1 p-5'} my-2 space-y-4`}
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

const num = (v: string): number | null => (v.trim() === '' ? null : Number(v))

// --- goal ------------------------------------------------------------------------------------

export function GoalForm({
  initial,
  goalId,
  onDone,
  onCancel,
}: {
  initial?: GoalFields
  goalId?: number
  onDone: (id: number) => void
  onCancel: () => void
}) {
  const [f, setF] = useState<GoalFields>(
    initial ?? {
      title: '',
      description: '',
      target_date: null,
      hours_per_week: null,
    },
  )
  const write = useWrite(
    (body: GoalFields) => (goalId ? api.updateGoal(goalId, body) : api.createGoal(body)),
    (r) => onDone(r.id),
  )
  return (
    <FormShell
      title={goalId ? 'Edit goal' : 'New goal'}
      submitLabel={goalId ? 'Save goal' : 'Create draft'}
      onSubmit={() => write.mutate({ ...f, title: f.title.trim() })}
      onCancel={onCancel}
      pending={write.isPending}
      error={write.error}
      tinted={false}
    >
      <TextInput
        label="What do you want to learn?"
        required
        value={f.title}
        onChange={(e) => setF({ ...f, title: e.target.value })}
        placeholder="Learn Docker"
        autoFocus
      />
      <TextArea
        label="Why, and what done looks like"
        value={f.description}
        onChange={(e) => setF({ ...f, description: e.target.value })}
        hint="Optional. Markdown works."
      />
      <div className="grid gap-4 sm:grid-cols-2">
        <TextInput
          label="Target date"
          type="date"
          value={f.target_date ?? ''}
          onChange={(e) => setF({ ...f, target_date: e.target.value || null })}
        />
        <TextInput
          label="Hours per week"
          type="number"
          min={0.5}
          max={100}
          step={0.5}
          value={f.hours_per_week ?? ''}
          onChange={(e) => setF({ ...f, hours_per_week: num(e.target.value) })}
        />
      </div>
      {!goalId && (
        <p className="text-body-sm text-ink-subtle">
          It starts as a draft. Add modules and topics yourself, or ask your agent to draft them; approve it when it
          looks right.
        </p>
      )}
    </FormShell>
  )
}

// --- modules ---------------------------------------------------------------------------------

export function ModuleForm({
  initial,
  moduleId,
  targetDate = null,
  onDone,
  onCancel,
}: {
  initial?: ModuleFields
  moduleId?: number
  /** The module's target date, set through /dates (a separate, undoable change). */
  targetDate?: string | null
  onDone: () => void
  onCancel: () => void
}) {
  const { goalId } = useRoadmapEdit()
  const [f, setF] = useState<ModuleFields>(initial ?? { title: '', milestone: '', guide_md: '' })
  const [date, setDate] = useState(targetDate ?? '')
  const write = useWrite(async (body: ModuleFields) => {
    const saved = moduleId ? await api.updateModule(moduleId, body) : await api.addModule(goalId, body)
    const id = moduleId ?? (saved as { id: number }).id
    if ((date || null) !== targetDate) await api.setDates(goalId, { modules: [{ module_id: id, date: date || null }] })
    return saved
  }, onDone)
  return (
    <FormShell
      title={moduleId ? 'Edit module' : 'New module'}
      submitLabel={moduleId ? 'Save module' : 'Add module'}
      onSubmit={() => write.mutate(f)}
      onCancel={onCancel}
      pending={write.isPending}
      error={write.error}
      tinted={Boolean(moduleId)}
    >
      <TextInput
        label="Title"
        required
        value={f.title}
        onChange={(e) => setF({ ...f, title: e.target.value })}
        autoFocus
      />
      <TextInput
        label="Milestone"
        value={f.milestone}
        onChange={(e) => setF({ ...f, milestone: e.target.value })}
        hint="Something you build or do that proves the module is done."
      />
      <TextInput
        label="Target date"
        type="date"
        value={date}
        onChange={(e) => setDate(e.target.value)}
        hint="Optional: when you want this module done. The Timeline shows whether it fits."
      />
      <TextArea
        label="Guide"
        rows={4}
        value={f.guide_md}
        onChange={(e) => setF({ ...f, guide_md: e.target.value })}
        hint="Optional notes on how to work through it. Markdown works."
      />
    </FormShell>
  )
}

// --- topics ----------------------------------------------------------------------------------

function TopicFieldsEditor({
  f,
  setF,
  isParent,
}: {
  f: TopicFields
  setF: (f: TopicFields) => void
  isParent: boolean
}) {
  const { maxHours } = useRoadmapEdit()
  return (
    <>
      <div className="grid gap-4 sm:grid-cols-[1fr_9rem]">
        <TextInput
          label="Title"
          required
          value={f.title}
          onChange={(e) => setF({ ...f, title: e.target.value })}
          autoFocus
        />
        {!isParent && (
          <TextInput
            label="Hours"
            type="number"
            required
            min={0.25}
            max={maxHours}
            step={0.25}
            value={f.est_hours}
            onChange={(e) => setF({ ...f, est_hours: Number(e.target.value) })}
            hint={`At most ${hours(maxHours)}`}
          />
        )}
      </div>
      <TextArea
        label="Description"
        value={f.description}
        onChange={(e) => setF({ ...f, description: e.target.value })}
        hint="What it is and why it matters."
      />
      {!isParent && (
        <>
          <ListEditor
            label="Concepts"
            items={f.concepts}
            onChange={(concepts) => setF({ ...f, concepts })}
            addLabel="Add concept"
            hint="Ideas and terms to understand."
          />
          <ListEditor
            label="Outcomes"
            items={f.outcomes}
            onChange={(outcomes) => setF({ ...f, outcomes })}
            addLabel="Add outcome"
            hint="What you can do when done, so you can check it."
          />
          <TextArea
            label="How to proceed"
            rows={4}
            value={f.approach}
            onChange={(e) => setF({ ...f, approach: e.target.value })}
            hint="The order, what to read, the exercises. Markdown works."
          />
        </>
      )}
    </>
  )
}

const clean = (f: TopicFields): TopicFields => ({
  ...f,
  title: f.title.trim(),
  concepts: cleanList(f.concepts),
  outcomes: cleanList(f.outcomes),
})

export function TopicForm({
  topic,
  moduleId,
  parentId,
  onDone,
  onCancel,
}: {
  topic?: TopicNode
  moduleId?: number
  parentId?: number
  onDone: (warnings: string[]) => void
  onCancel: () => void
}) {
  const [f, setF] = useState<TopicFields>(topic ? topicFields(topic) : emptyTopic())
  const write = useWrite(
    (body: TopicFields) => (topic ? api.updateTopic(topic.id, body) : api.addTopic(moduleId!, body, parentId)),
    (r) => onDone(r.warnings),
  )
  return (
    <FormShell
      title={topic ? `Edit “${topic.title}”` : 'New topic'}
      submitLabel={topic ? 'Save topic' : 'Add topic'}
      onSubmit={() => write.mutate(clean(f))}
      onCancel={onCancel}
      pending={write.isPending}
      error={write.error}
    >
      <TopicFieldsEditor f={f} setF={setF} isParent={false} />
    </FormShell>
  )
}

/** A section groups topics (a subsection, inside a section). It has a title and an optional description. */
export function SectionForm({
  section,
  moduleId,
  parentId,
  onDone,
  onCancel,
}: {
  section?: TopicNode
  moduleId?: number
  parentId?: number
  onDone: () => void
  onCancel: () => void
}) {
  const [f, setF] = useState<SectionFields>({ title: section?.title ?? '', description: section?.description ?? '' })
  const write = useWrite(
    (body: SectionFields) =>
      section ? api.updateTopic(section.id, body) : api.addSection(moduleId!, body, parentId),
    onDone,
  )
  const noun = parentId ? 'subsection' : 'section'
  return (
    <FormShell
      title={section ? `Edit “${section.title}”` : `New ${noun}`}
      submitLabel={section ? 'Save' : `Add ${noun}`}
      onSubmit={() => write.mutate({ title: f.title.trim(), description: f.description.trim() })}
      onCancel={onCancel}
      pending={write.isPending}
      error={write.error}
    >
      <TextInput
        label="Title"
        required
        value={f.title}
        onChange={(e) => setF({ ...f, title: e.target.value })}
        hint={section ? undefined : 'A group of topics, like “Learn OOP”. Add its topics next.'}
        autoFocus
      />
      <TextArea
        label="Description"
        rows={2}
        value={f.description}
        onChange={(e) => setF({ ...f, description: e.target.value })}
        hint="Optional: what it covers and why."
      />
    </FormShell>
  )
}

/** Turn a topic into smaller topics in its place, each small enough for one day. */
export function SplitForm({ topic, onDone, onCancel }: { topic: TopicNode; onDone: () => void; onCancel: () => void }) {
  const { maxHours } = useRoadmapEdit()
  const [parts, setParts] = useState<TopicFields[]>(() => proposeSplit(topic, maxHours))
  const write = useWrite((p: TopicFields[]) => api.splitTopic(topic.id, p), onDone)
  const set = (i: number, patch: Partial<TopicFields>) =>
    setParts(parts.map((p, j) => (j === i ? { ...p, ...patch } : p)))
  const total = parts.reduce((sum, p) => sum + (p.est_hours || 0), 0)
  return (
    <FormShell
      title={`Split “${topic.title}”`}
      submitLabel={`Split into ${parts.length}`}
      onSubmit={() => write.mutate(parts.map(clean))}
      onCancel={onCancel}
      pending={write.isPending}
      error={write.error}
    >
      <p className="max-w-[60ch] text-body-sm text-ink-muted">
        Each part becomes a topic of its own, in the same place, that you can finish by itself. Concepts and outcomes
        are shared out in order; open a part later to fill in its detail.
        {topic.mastery > 0 && ' Progress you made on this topic carries over to every part.'}
      </p>
      <ol className="space-y-2">
        {parts.map((p, i) => (
          <li key={i} className="grid grid-cols-[1fr_auto] items-end gap-2 sm:grid-cols-[1fr_6.5rem_auto]">
            <div className="col-span-2 sm:col-span-1">
              <TextInput
                label={`Part ${i + 1}`}
                required
                value={p.title}
                onChange={(e) => set(i, { title: e.target.value })}
              />
            </div>
            <TextInput
              label="Hours"
              type="number"
              required
              min={0.25}
              max={maxHours}
              step={0.25}
              value={p.est_hours}
              onChange={(e) => set(i, { est_hours: Number(e.target.value) })}
            />
            <IconButton
              label={`Remove part ${i + 1}`}
              className="mb-0.5"
              disabled={parts.length <= 2}
              onClick={() => setParts(parts.filter((_, j) => j !== i))}
            >
              <X size={15} aria-hidden />
            </IconButton>
          </li>
        ))}
      </ol>
      <div className="flex flex-wrap items-center gap-3">
        <Button
          variant="quiet"
          onClick={() =>
            setParts([
              ...parts,
              {
                ...emptyTopic(),
                title: `${topic.title}, part ${parts.length + 1}`,
              },
            ])
          }
        >
          <Plus size={14} aria-hidden /> Add part
        </Button>
        <span className="numerals text-body-sm text-ink-subtle">
          {hours(total)} in all (was {hours(topic.est_hours)})
        </span>
      </div>
    </FormShell>
  )
}

// --- shared row controls ---------------------------------------------------------------------

/** Move up, move down, and remove (after a confirm), for a module or a topic. */
export function RowControls({
  name,
  first,
  last,
  onMove,
  onRemove,
  children,
}: {
  name: string
  first: boolean
  last: boolean
  onMove: (d: 'up' | 'down') => Promise<unknown>
  onRemove: () => Promise<unknown>
  children?: ReactNode
}) {
  const [confirming, setConfirming] = useState(false)
  const move = useWrite(onMove)
  const remove = useWrite(() => onRemove())
  if (confirming)
    return (
      <div className="flex flex-wrap items-center gap-2 text-body-sm" role="group" aria-label={`Remove ${name}`}>
        <span className="text-ink">Remove “{name}”? You can undo it on Changes.</span>
        <Button variant="danger" className="h-8" disabled={remove.isPending} onClick={() => remove.mutate(undefined)}>
          Remove
        </Button>
        <Button variant="quiet" onClick={() => setConfirming(false)}>
          Keep
        </Button>
        <FormError error={remove.error} />
      </div>
    )
  return (
    <div className="flex flex-wrap items-center gap-0.5">
      {children}
      <IconButton label={`Move ${name} up`} disabled={first || move.isPending} onClick={() => move.mutate('up')}>
        <ArrowUp size={15} aria-hidden />
      </IconButton>
      <IconButton label={`Move ${name} down`} disabled={last || move.isPending} onClick={() => move.mutate('down')}>
        <ArrowDown size={15} aria-hidden />
      </IconButton>
      <IconButton label={`Remove ${name}`} className="hover:text-danger" onClick={() => setConfirming(true)}>
        <Trash2 size={15} aria-hidden />
      </IconButton>
      <FormError error={move.error} />
    </div>
  )
}

/** A topic too big for one day: says so in words, and offers the split. */
export function TooBig({ topic, onSplit }: { topic: TopicNode; onSplit?: () => void }) {
  const { maxHours } = useRoadmapEdit()
  if (topic.kind === 'section' || topic.est_hours <= maxHours) return null
  return (
    <span className="mt-1 flex flex-wrap items-center gap-2 text-body-sm text-warning">
      Too big for one day ({hours(topic.est_hours)}, at most {hours(maxHours)}).
      {!onSplit && ' Lower its hours, or split it into smaller topics.'}
      {onSplit && (
        <Button variant="quiet" className="h-7 text-primary-hover" onClick={onSplit}>
          <Scissors size={14} aria-hidden /> Split it
        </Button>
      )}
    </span>
  )
}
