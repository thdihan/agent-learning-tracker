import { useQuery } from '@tanstack/react-query'
import { Plus, X } from 'lucide-react'
import { type FormEvent, type ReactNode, useId, useState } from 'react'
import { api, type EvidenceKind, type GoalTree, type LevelFields, type MasteryLevel, type TopicNode } from '../lib/api'
import { lineColor, topicLines } from '../lib/lines'
import { MASTERY_LABELS } from '../lib/mastery'
import { useWrite } from '../lib/useWrite'
import { Button, Field, FormError, IconButton, TextArea, TextInput } from './Form'
import { MasteryChip, StationMark } from './Mastery'

/** The learner logs a session and sets topic levels themselves: any level, up or down. */

const KINDS: { value: EvidenceKind; label: string }[] = [
  { value: 'read', label: 'Read' },
  { value: 'watch', label: 'Watched' },
  { value: 'exercise', label: 'Exercises' },
  { value: 'code', label: 'Coded' },
  { value: 'project', label: 'Project' },
  { value: 'teach', label: 'Taught it' },
]

const CONTROL =
  'h-9 w-full rounded-md border border-hairline-strong bg-surface-1 px-3 text-body text-ink hover:border-ink-subtle focus:border-primary'

interface Leaf {
  topic: TopicNode
  moduleId: number
  /** The parent topic, for a subtopic. */
  parent: string | null
  path: string
  line: number
}

function leaves(tree: GoalTree | undefined): Leaf[] {
  const lines = topicLines(tree)
  const out: Leaf[] = []
  tree?.modules.forEach((m) =>
    m.topics.forEach((t) => {
      const line = lines.get(t.id) ?? 0
      if (!t.subtopics.length) out.push({ topic: t, moduleId: m.id, parent: null, path: m.title, line })
      t.subtopics.forEach((sub) =>
        out.push({ topic: sub, moduleId: m.id, parent: t.title, path: `${m.title} › ${t.title}`, line }),
      )
    }),
  )
  return out
}

/** Four stations to pick from: the level you are at now with this topic. */
function LevelChoice({
  value,
  onChange,
  color,
  name,
}: {
  value: MasteryLevel
  onChange: (l: MasteryLevel) => void
  color: string
  name: string
}) {
  return (
    <div role="radiogroup" aria-label={`Level for ${name}`} className="flex flex-wrap gap-1">
      {([0, 1, 2, 3] as MasteryLevel[]).map((l) => (
        <label
          key={l}
          className={`inline-flex h-8 cursor-pointer items-center gap-1.5 rounded-full border px-2.5 text-body-sm transition-colors duration-150 has-focus-visible:outline-2 has-focus-visible:outline-primary ${
            value === l ? 'border-ink bg-surface-2 font-medium text-ink' : 'border-hairline-strong text-ink-subtle hover:text-ink'
          }`}
        >
          <input type="radio" name={name} className="sr-only" checked={value === l} onChange={() => onChange(l)} />
          <StationMark level={l} color={l === 0 ? 'var(--color-ink-tertiary)' : color} size={13} />
          {MASTERY_LABELS[l]}
        </label>
      ))}
    </div>
  )
}

/** Pick topics from the roadmap and set where you are with each. */
function LevelPicker({
  goalId,
  levels,
  onChange,
}: {
  goalId: number
  levels: LevelFields[]
  onChange: (levels: LevelFields[]) => void
}) {
  const tree = useQuery({ queryKey: ['tree', goalId], queryFn: () => api.tree(goalId) })
  const plan = useQuery({ queryKey: ['plan', goalId], queryFn: () => api.plan(goalId) })
  const selectId = useId()
  const all = leaves(tree.data)
  const byId = new Map(all.map((x) => [x.topic.id, x]))
  const chosen = new Set(levels.map((x) => x.topic_id))
  const add = (id: number) => {
    const leaf = byId.get(id)
    if (!leaf || chosen.has(id)) return
    onChange([...levels, { topic_id: id, level: Math.min(3, leaf.topic.mastery + 1) as MasteryLevel, evidence_kind: null }])
  }
  const set = (i: number, patch: Partial<LevelFields>) => onChange(levels.map((x, j) => (j === i ? { ...x, ...patch } : x)))
  // Topics you worked on today, one click away.
  const fromPlan = (plan.data?.blocks ?? []).filter(
    (b) => b.topic_id != null && b.status !== 'skipped' && byId.has(b.topic_id) && !chosen.has(b.topic_id),
  )

  return (
    <fieldset className="min-w-0 space-y-3">
      <legend className="text-body-sm font-medium text-ink">Topics and where you are now</legend>
      {fromPlan.length > 0 && (
        <div className="flex flex-wrap items-center gap-1.5">
          <span className="text-body-sm text-ink-subtle">From today's plan:</span>
          {fromPlan.map((b) => (
            <Button key={b.id} variant="quiet" className="h-7 border border-hairline-strong" onClick={() => add(b.topic_id!)}>
              <Plus size={13} aria-hidden /> {byId.get(b.topic_id!)!.topic.title}
            </Button>
          ))}
        </div>
      )}
      <ol className="space-y-3">
        {levels.map((x, i) => {
          const leaf = byId.get(x.topic_id)
          if (!leaf) return null
          const color = lineColor(leaf.line)
          return (
            <li key={x.topic_id} className="space-y-2 rounded-md bg-surface-2/70 p-3">
              <div className="flex items-start gap-2">
                <span className="min-w-0 flex-1">
                  <span className="block text-body text-ink">{leaf.topic.title}</span>
                  <span className="block text-body-sm text-ink-subtle">{leaf.path}</span>
                </span>
                <span className="hidden text-body-sm text-ink-subtle sm:inline">now</span>
                <MasteryChip level={leaf.topic.mastery} color={color} />
                <IconButton label={`Remove ${leaf.topic.title}`} onClick={() => onChange(levels.filter((_, j) => j !== i))}>
                  <X size={15} aria-hidden />
                </IconButton>
              </div>
              <LevelChoice
                value={x.level}
                onChange={(level) => set(i, { level })}
                color={color}
                name={`level-${x.topic_id}`}
              />
              <label className="flex flex-wrap items-center gap-2 text-body-sm text-ink-subtle">
                How
                <select
                  value={x.evidence_kind ?? ''}
                  onChange={(e) => set(i, { evidence_kind: (e.target.value || null) as EvidenceKind | null })}
                  className="h-8 rounded-md border border-hairline-strong bg-surface-1 px-2 text-body-sm text-ink hover:border-ink-subtle"
                >
                  <option value="">Not saying</option>
                  {KINDS.map((k) => (
                    <option key={k.value} value={k.value}>
                      {k.label}
                    </option>
                  ))}
                </select>
                {x.level === leaf.topic.mastery && <span>Same as now: nothing changes.</span>}
              </label>
            </li>
          )
        })}
      </ol>
      <Field label="Add a topic" id={selectId}>
        <select id={selectId} value="" onChange={(e) => add(Number(e.target.value))} className={`mt-1.5 ${CONTROL}`}>
          <option value="">Choose a topic…</option>
          {tree.data?.modules.map((m) => (
            <optgroup key={m.id} label={m.title}>
              {all
                .filter((x) => x.moduleId === m.id && !chosen.has(x.topic.id))
                .map((x) => (
                  <option key={x.topic.id} value={x.topic.id}>
                    {x.parent ? `${x.parent} › ${x.topic.title}` : x.topic.title} ·{' '}
                    {MASTERY_LABELS[x.topic.mastery].toLowerCase()}
                  </option>
                ))}
            </optgroup>
          ))}
        </select>
      </Field>
    </fieldset>
  )
}

function FormFrame({
  title,
  children,
  onSubmit,
  onCancel,
  pending,
  error,
  submitLabel,
}: {
  title: string
  children: ReactNode
  onSubmit: () => void
  onCancel: () => void
  pending: boolean
  error: Error | null
  submitLabel: string
}) {
  return (
    <form
      className="mt-6 max-w-[720px] space-y-4 rounded-lg border border-hairline-strong bg-surface-1 p-5"
      onSubmit={(e: FormEvent) => {
        e.preventDefault()
        onSubmit()
      }}
      onKeyDown={(e) => e.key === 'Escape' && onCancel()}
    >
      <h2 className="font-display text-heading text-ink">{title}</h2>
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

export function LogForm({ goalId, today, onDone }: { goalId: number; today: string; onDone: () => void }) {
  const [text, setText] = useState('')
  const [hours, setHours] = useState('')
  const [day, setDay] = useState(today)
  const [levels, setLevels] = useState<LevelFields[]>([])
  const write = useWrite(
    () =>
      api.logByHand(goalId, {
        raw_text: text.trim(),
        hours: hours.trim() ? Number(hours) : null,
        day,
        levels,
      }),
    onDone,
  )
  return (
    <FormFrame
      title="Log a session"
      submitLabel="Save log"
      onSubmit={() => write.mutate(undefined)}
      onCancel={onDone}
      pending={write.isPending}
      error={write.error}
    >
      <TextArea
        label="What did you do?"
        value={text}
        onChange={(e) => setText(e.target.value)}
        placeholder="Read chapter 3 on networking and built a bridge network with two containers."
        hint="In your own words. With no topics below, it waits for your agent to match it."
        autoFocus
      />
      <div className="grid gap-4 sm:grid-cols-2">
        <TextInput label="Day" type="date" required max={today} value={day} onChange={(e) => setDay(e.target.value)} />
        <TextInput
          label="Hours"
          type="number"
          min={0}
          max={24}
          step={0.25}
          value={hours}
          onChange={(e) => setHours(e.target.value)}
          hint="Optional"
        />
      </div>
      <LevelPicker goalId={goalId} levels={levels} onChange={setLevels} />
    </FormFrame>
  )
}

/** Set the levels for a log that waits for matching, instead of the agent. */
export function SetLevelsForm({ goalId, logId, onDone }: { goalId: number; logId: number; onDone: () => void }) {
  const [levels, setLevels] = useState<LevelFields[]>([])
  const write = useWrite(() => api.setLevels(logId, levels), onDone)
  return (
    <FormFrame
      title="Set the levels yourself"
      submitLabel="Save levels"
      onSubmit={() => write.mutate(undefined)}
      onCancel={onDone}
      pending={write.isPending}
      error={write.error}
    >
      <LevelPicker goalId={goalId} levels={levels} onChange={setLevels} />
    </FormFrame>
  )
}
