import { useQuery } from '@tanstack/react-query'
import { Check, Crosshair, EllipsisVertical, Pencil, RotateCcw, X } from 'lucide-react'
import { useEffect, useId, useRef, useState } from 'react'
import { Link } from 'react-router-dom'
import { Button, FormError, IconButton, TextInput } from '../components/Form'
import { GoalPicker } from '../components/GoalPicker'
import { ScreenHeader } from '../components/Layout'
import { MasteryChip, StationMark } from '../components/Mastery'
import { ProgressBar } from '../components/ProgressBar'
import { EmptyState, ErrorState, SkeletonRows } from '../components/States'
import { api, type Focus, type FocusFields, type FocusItem, type MasteryLevel } from '../lib/api'
import { hours } from '../lib/format'
import { isRunning, useJustChanged, useSelectedGoal } from '../lib/hooks'
import { lineColor } from '../lib/lines'
import { MASTERY_LABELS } from '../lib/mastery'
import { useWrite } from '../lib/useWrite'
import { TodaySession } from './Today'
import { DueForRevision } from '../components/DueForRevision'

/**
 * The home screen: what you are working on now. Focuses (short-term goals) come first; finishing a
 * topic there moves the roadmap at once. Today's session, an optional day plan, sits below.
 */
export function NowScreen() {
  const { goals, list, selected, select, params, setParams } = useSelectedGoal()
  const running = list.filter(isRunning)
  const picked = list.find((g) => g.goal_id === Number(params.get('goal')))
  // With two or more running roadmaps, Now shows them all unless you pick one.
  const combined = !picked && running.length >= 2
  const goal = combined ? null : selected
  return (
    <>
      <ScreenHeader title="Now">
        <GoalPicker list={list} selected={goal} select={select} onAll={running.length >= 2 ? () => setParams({}) : undefined} />
      </ScreenHeader>
      <div className="max-w-[880px] pb-10">
        {goals.isPending ? (
          <SkeletonRows />
        ) : goals.isError ? (
          <ErrorState error={goals.error} onRetry={() => void goals.refetch()} />
        ) : list.length === 0 ? (
          <EmptyState
            title="No roadmap yet"
            body="Focuses come from a roadmap. Start one on Roadmap (or import one as JSON), or ask your agent to build one from the resources you want to learn from."
            phrase={'Use the build_roadmap prompt with these resources:\n- <link to a roadmap or course>'}
          />
        ) : (
          <>
            <Focuses goalId={goal?.goal_id} showGoal={goal == null} />
            {(goal ? isRunning(goal) : running.length > 0) && <DueForRevision goalId={goal?.goal_id} showGoal={goal == null} />}
            {(goal ? isRunning(goal) : running.length > 0) && (
              <TodaySession goal={goal} running={running} focus={select} />
            )}
          </>
        )}
      </div>
    </>
  )
}

function Focuses({ goalId, showGoal }: { goalId?: number; showGoal: boolean }) {
  const focuses = useQuery({
    queryKey: ['focuses', 'now', goalId ?? 'all'],
    queryFn: () => api.focuses(goalId, true),
  })
  if (focuses.isPending) return <SkeletonRows />
  if (focuses.isError) return <ErrorState error={focuses.error} onRetry={() => void focuses.refetch()} />
  // The focus you are working on comes first; an agent's suggestion waits below it.
  const open = [...focuses.data.filter((f) => f.status === 'active' || f.status === 'done'), ...focuses.data.filter((f) => f.status === 'proposed')]
  const closed = focuses.data.filter((f) => f.status === 'closed')
  return (
    <div className="pt-6 md:pt-8">
      {open.length === 0 ? (
        <EmptyState
          title="Nothing in focus"
          body="A focus is what you're working on now, with no daily deadline: a module, a section or a few topics. On Roadmap, choose Focus next to any of them. Ticking a topic off here updates your roadmap straight away."
          phrase="Make a focus for the next section of my roadmap, to finish this week."
        >
          <Link
            to={goalId ? `/roadmap?goal=${goalId}` : '/roadmap'}
            className="inline-flex h-9 items-center gap-1.5 rounded-full bg-primary px-4 text-body-sm font-semibold text-on-primary transition-colors duration-150 hover:bg-primary-hover"
          >
            <Crosshair size={15} aria-hidden /> Pick from the roadmap
          </Link>
        </EmptyState>
      ) : (
        <ol className="space-y-6" aria-label="Focuses">
          {open.map((f) => (
            <FocusView key={f.id} focus={f} showGoal={showGoal} />
          ))}
        </ol>
      )}
      {closed.length > 0 && (
        <details className="mt-8 text-body-sm">
          <summary className="cursor-pointer text-ink-subtle hover:text-ink">
            {closed.length} closed {closed.length === 1 ? 'focus' : 'focuses'}
          </summary>
          <ul className="mt-3 divide-y divide-hairline rounded-lg border border-hairline bg-surface-1">
            {closed.map((f) => (
              <ClosedFocus key={f.id} focus={f} showGoal={showGoal} />
            ))}
          </ul>
        </details>
      )}
    </div>
  )
}

function targetLine(f: Focus): string | null {
  if (!f.target_date) return null
  const when = new Date(`${f.target_date}T00:00`).toLocaleDateString(undefined, { weekday: 'short', month: 'short', day: 'numeric' })
  if (f.status === 'done' || f.days_left == null) return `Target ${when}`
  if (f.days_left < 0) return `Target ${when} · ${-f.days_left} ${f.days_left === -1 ? 'day' : 'days'} past`
  if (f.days_left === 0) return `Target today`
  return `Target ${when} · ${f.days_left} ${f.days_left === 1 ? 'day' : 'days'} left`
}

/** One focus: progress, the next topic, and every topic grouped by where it sits on the roadmap. */
function FocusView({ focus: f, showGoal }: { focus: Focus; showGoal: boolean }) {
  const [editing, setEditing] = useState(false)
  const changed = useJustChanged(f.done)
  const update = useWrite((body: Partial<FocusFields>) => api.updateFocus(f.id, body))
  const headingId = `focus-${f.id}`
  const meta = [showGoal ? f.goal_title : null, targetLine(f), f.status === 'proposed' ? 'Suggested by your agent' : null].filter(Boolean)
  const proposed = f.status === 'proposed'
  const groups = groupItems(f.items.filter((i) => !i.removed))
  return (
    <li>
      <section aria-labelledby={headingId} className="rounded-lg border border-hairline bg-surface-1">
        <div className="px-4 pt-4 md:px-5 md:pt-5">
          {editing ? (
            <FocusForm focus={f} onDone={() => setEditing(false)} />
          ) : (
            <div className="flex flex-wrap items-start justify-between gap-x-4 gap-y-2">
              <div className="min-w-0">
                <h2 id={headingId} className="text-title text-ink">
                  {f.title}
                </h2>
                {meta.length > 0 && <p className="mt-0.5 text-body-sm text-ink-subtle">{meta.join(' · ')}</p>}
                {f.note && <p className="mt-1.5 max-w-[68ch] text-body-sm text-ink-muted">{f.note}</p>}
              </div>
              <div className="flex flex-wrap items-center gap-1.5">
                {proposed ? (
                  <>
                    <Button variant="primary" disabled={update.isPending} onClick={() => update.mutate({ status: 'active' })}>
                      <Check size={15} aria-hidden /> Start this focus
                    </Button>
                    <Button variant="quiet" disabled={update.isPending} onClick={() => update.mutate({ status: 'closed' })}>
                      Dismiss
                    </Button>
                  </>
                ) : (
                  <>
                    <Button variant="quiet" onClick={() => setEditing(true)}>
                      <Pencil size={14} aria-hidden /> Edit
                    </Button>
                    <Button
                      variant={f.status === 'done' ? 'primary' : 'quiet'}
                      disabled={update.isPending}
                      onClick={() => update.mutate({ status: 'closed' })}
                    >
                      {f.status === 'done' ? <Check size={15} aria-hidden /> : <X size={14} aria-hidden />}
                      {f.status === 'done' ? 'Close focus' : 'Close'}
                    </Button>
                  </>
                )}
              </div>
            </div>
          )}
          <FormError error={update.error} />
          <div className={`mt-4 max-w-[560px] rounded-md ${changed}`}>
            <p className="flex flex-wrap items-baseline gap-x-3 text-body text-ink-subtle">
              <span>
                <span className="numerals text-[1.5rem] font-extrabold text-ink">{f.done}</span>
                <span className="numerals">
                  {' '}
                  of {f.total} {f.total === 1 ? 'topic' : 'topics'}
                </span>
              </span>
              <span className="numerals">
                {hours(f.hours_done)} of {hours(f.hours_total)}
              </span>
            </p>
            <div className="mt-2.5">
              <ProgressBar value={f.total ? (f.done / f.total) * 100 : 0} label={`${f.title}: topics done`} />
            </div>
          </div>
          {f.status === 'done' && (
            <p className="mt-3 max-w-[68ch] text-body-sm text-ink-muted">
              Every topic is done and on your roadmap. Close the focus, or add more from Roadmap.
            </p>
          )}
          {proposed && (
            <p className="mt-3 max-w-[68ch] text-body-sm text-ink-muted">
              Your agent suggested this focus. Start it to tick topics off, or dismiss it.
            </p>
          )}
          {f.goal_paused && (
            <p className="mt-3 max-w-[68ch] text-body-sm text-warning">
              Its roadmap is paused. Resume it on Roadmap to work on this focus.
            </p>
          )}
        </div>
        <div className="mt-4 border-t border-hairline px-2 pt-2 pb-3 md:px-3">
          {groups.map((g) => (
            <div key={g.key} className="pt-2">
              <p className="px-2 pb-1 text-caption font-semibold text-ink-subtle">{g.label}</p>
              <ul>
                {g.items.map((item) => (
                  <ItemRow
                    key={item.id}
                    item={item}
                    here={!proposed && item.id === f.next?.id}
                    locked={proposed || f.goal_paused}
                    single={f.total === 1}
                  />
                ))}
              </ul>
            </div>
          ))}
        </div>
      </section>
    </li>
  )
}

/** Consecutive items under the same module and sections share one heading. */
function groupItems(items: FocusItem[]): { key: string; label: string; items: FocusItem[] }[] {
  const out: { key: string; label: string; items: FocusItem[] }[] = []
  for (const item of items) {
    const label = [item.module, ...item.sections].join(' › ')
    const last = out.at(-1)
    if (last && last.label === label) last.items.push(item)
    else out.push({ key: `${label}-${item.id}`, label, items: [item] })
  }
  return out
}

function ItemRow({ item, here, locked, single }: { item: FocusItem; here: boolean; locked: boolean; single: boolean }) {
  const finish = useWrite((level?: MasteryLevel) => api.finishItem(item.id, level))
  const reopen = useWrite(() => api.reopenItem(item.id))
  const remove = useWrite(() => api.removeFocusItem(item.id))
  const busy = finish.isPending || reopen.isPending || remove.isPending
  const color = lineColor(item.module_index)
  const changed = useJustChanged(item.done)
  const error = finish.error ?? reopen.error ?? remove.error
  return (
    <li className={`rounded-md ${changed}`}>
      <div className="grid grid-cols-[34px_minmax(0,1fr)_auto] items-start gap-x-2 rounded-md px-1 py-1.5 transition-colors duration-150 hover:bg-surface-2/40 md:grid-cols-[34px_minmax(0,1fr)_auto_52px_32px]">
        <button
          type="button"
          role="checkbox"
          aria-checked={item.done}
          aria-label={`${item.title}: ${item.done ? 'done, reopen it' : `mark done (${MASTERY_LABELS[item.target_level].toLowerCase()})`}`}
          disabled={busy || locked}
          onClick={() => (item.done ? reopen.mutate(undefined) : finish.mutate(undefined))}
          className="group/check grid size-[30px] place-items-center rounded-md transition-transform duration-150 ease-out-quick enabled:active:scale-90 disabled:cursor-not-allowed disabled:opacity-55"
        >
          <span
            className={`grid size-[22px] place-items-center rounded-[6px] border-2 transition-colors duration-150 ${
              item.done
                ? 'border-primary bg-primary text-on-primary'
                : 'border-ink-subtle bg-surface-1 text-transparent group-enabled/check:group-hover/check:border-primary group-enabled/check:group-hover/check:text-ink-tertiary'
            }`}
          >
            <Check size={14} strokeWidth={3} aria-hidden />
          </span>
        </button>
        <div className="min-w-0 pt-[5px]">
          <div className="flex flex-wrap items-center gap-x-2 gap-y-1">
            <StationMark level={item.mastery} color={color} size={13} />
            <span className={`text-body ${item.done ? 'text-ink-muted' : 'text-ink'}`}>{item.title}</span>
            {here && (
              <span className="inline-flex h-6 items-center rounded-full border border-primary-hover px-2.5 text-caption font-semibold text-primary-hover">
                Next up
              </span>
            )}
            {item.round > 1 && <span className="text-caption text-ink-subtle">Round {item.round}</span>}
          </div>
          <p className="mt-0.5 text-body-sm text-ink-subtle">
            {item.done
              ? `Done${item.done_at ? ` ${new Date(item.done_at).toLocaleDateString(undefined, { month: 'short', day: 'numeric' })}` : ''}, reached ${MASTERY_LABELS[item.done_level ?? item.mastery].toLowerCase()}`
              : `Finishing it makes it ${MASTERY_LABELS[item.target_level].toLowerCase()}`}
          </p>
          <span className="mt-1 flex items-center gap-2 md:hidden">
            <MasteryChip level={item.mastery} color={color} />
            <span className="numerals text-body-sm text-ink-subtle">{hours(item.est_hours)}</span>
          </span>
          {error && (
            <div className="mt-1">
              <FormError error={error} />
            </div>
          )}
        </div>
        <span className="hidden pt-1 md:block">
          <MasteryChip level={item.mastery} color={color} />
        </span>
        <span className="hidden pt-1.5 text-right numerals text-body-sm text-ink-subtle md:block">{hours(item.est_hours)}</span>
        <ItemMenu
          item={item}
          disabled={busy || locked}
          canRemove={!single}
          onLevel={(l) => finish.mutate(l)}
          onRemove={() => remove.mutate(undefined)}
        />
      </div>
    </li>
  )
}

/** More ways to finish a topic: at a level you choose, or take it out of the focus. */
function ItemMenu({
  item,
  disabled,
  canRemove,
  onLevel,
  onRemove,
}: {
  item: FocusItem
  disabled: boolean
  canRemove: boolean
  onLevel: (l: MasteryLevel) => void
  onRemove: () => void
}) {
  const [open, setOpen] = useState(false)
  const id = useId()
  const box = useRef<HTMLDivElement>(null)
  useEffect(() => {
    if (!open) return
    const close = (e: MouseEvent) => box.current && !box.current.contains(e.target as Node) && setOpen(false)
    document.addEventListener('mousedown', close)
    return () => document.removeEventListener('mousedown', close)
  }, [open])
  const pick = (fn: () => void) => {
    setOpen(false)
    fn()
  }
  return (
    <div ref={box} className="relative" onKeyDown={(e) => e.key === 'Escape' && setOpen(false)}>
      <IconButton
        label={`More for ${item.title}`}
        className="size-8"
        aria-expanded={open}
        aria-controls={id}
        disabled={disabled}
        onClick={() => setOpen((o) => !o)}
      >
        <EllipsisVertical size={15} aria-hidden />
      </IconButton>
      {open && (
        <div
          id={id}
          className="absolute top-full right-0 z-30 mt-1 w-60 rounded-md border border-hairline-strong bg-surface-1 p-1.5 shadow-[0_8px_24px_-8px_rgb(0_0_0/0.25)]"
        >
          {!item.done && (
            <>
              <p className="px-2 pt-1 pb-1.5 text-caption text-ink-subtle">Finish it as</p>
              {([1, 2, 3] as MasteryLevel[]).map((l) => (
                <button
                  key={l}
                  type="button"
                  onClick={() => pick(() => onLevel(l))}
                  className="flex w-full items-center gap-2 rounded-sm px-2 py-1.5 text-left text-body-sm text-ink transition-colors duration-150 hover:bg-surface-2"
                >
                  <StationMark level={l} color="var(--color-ink-muted)" size={13} />
                  {MASTERY_LABELS[l]}
                  {l === item.target_level && <span className="text-caption text-ink-subtle">(next level)</span>}
                </button>
              ))}
            </>
          )}
          {canRemove && (
            <button
              type="button"
              onClick={() => pick(onRemove)}
              className="mt-0.5 flex w-full items-center gap-2 rounded-sm px-2 py-1.5 text-left text-body-sm text-ink-muted transition-colors duration-150 hover:bg-surface-2 hover:text-ink"
            >
              <X size={14} aria-hidden /> Take out of this focus
            </button>
          )}
          {!canRemove && item.done && (
            <p className="px-2 py-1.5 text-body-sm text-ink-subtle">Untick it to set another level.</p>
          )}
        </div>
      )}
    </div>
  )
}

function FocusForm({ focus: f, onDone }: { focus: Focus; onDone: () => void }) {
  const [title, setTitle] = useState(f.title)
  const [note, setNote] = useState(f.note)
  const [target, setTarget] = useState(f.target_date ?? '')
  const save = useWrite((body: Partial<FocusFields>) => api.updateFocus(f.id, body), onDone)
  return (
    <form
      className="space-y-3 rounded-md bg-surface-2/70 p-4"
      onSubmit={(e) => {
        e.preventDefault()
        const body: Partial<FocusFields> = {}
        if (title.trim() !== f.title) body.title = title.trim()
        if (note.trim() !== f.note) body.note = note.trim()
        if ((target || null) !== f.target_date) body.target_date = target || null
        if (Object.keys(body).length === 0) onDone()
        else save.mutate(body)
      }}
      onKeyDown={(e) => e.key === 'Escape' && onDone()}
    >
      <TextInput label="Title" required value={title} onChange={(e) => setTitle(e.target.value)} autoFocus />
      <TextInput label="Note" value={note} onChange={(e) => setNote(e.target.value)} hint="Optional: why, or how you want to go about it." />
      <TextInput
        label="Target date"
        type="date"
        value={target}
        onChange={(e) => setTarget(e.target.value)}
        hint="Optional. Leave empty for no deadline."
      />
      <FormError error={save.error} />
      <div className="flex gap-2">
        <Button type="submit" variant="primary" disabled={save.isPending}>
          {save.isPending ? 'Saving…' : 'Save'}
        </Button>
        <Button variant="quiet" onClick={onDone}>
          Cancel
        </Button>
      </div>
    </form>
  )
}

function ClosedFocus({ focus: f, showGoal }: { focus: Focus; showGoal: boolean }) {
  const reopen = useWrite(() => api.updateFocus(f.id, { status: 'active' }))
  return (
    <li className="flex flex-wrap items-center justify-between gap-x-4 gap-y-1 px-4 py-3">
      <div className="min-w-0">
        <p className="text-body text-ink">{f.title}</p>
        <p className="text-body-sm text-ink-subtle">
          {[
            showGoal ? f.goal_title : null,
            `${f.done} of ${f.total} topics done`,
            f.closed_at
              ? `closed ${new Date(f.closed_at).toLocaleDateString(undefined, { month: 'short', day: 'numeric' })}`
              : null,
          ]
            .filter(Boolean)
            .join(' · ')}
        </p>
        <FormError error={reopen.error} />
      </div>
      <Button variant="quiet" disabled={reopen.isPending} onClick={() => reopen.mutate(undefined)}>
        <RotateCcw size={14} aria-hidden /> Reopen
      </Button>
    </li>
  )
}

