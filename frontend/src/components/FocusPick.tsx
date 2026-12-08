import { useQuery } from '@tanstack/react-query'
import { Crosshair, Plus } from 'lucide-react'
import { useEffect, useId, useRef, useState } from 'react'
import { Link } from 'react-router-dom'
import { api, type FocusPick } from '../lib/api'
import { useWrite } from '../lib/useWrite'
import { Button, FormError, IconButton } from './Form'

/**
 * Put part of a roadmap (a module, section or topic) into a focus: a new one, or an open one of
 * the same roadmap. Every atomic topic under the pick goes in.
 */
export function FocusPickButton({
  goalId,
  pick,
  title,
  compact = false,
  inFocus,
}: {
  goalId: number
  pick: FocusPick
  title: string
  /** An icon in a topic row; otherwise a labelled button. */
  compact?: boolean
  /** The open focus this topic already waits in. */
  inFocus?: { id: number; title: string } | null
}) {
  const [open, setOpen] = useState(false)
  const [done, setDone] = useState<string | null>(null)
  const menuId = useId()
  const box = useRef<HTMLSpanElement>(null)
  const focuses = useQuery({
    queryKey: ['focuses', goalId],
    queryFn: () => api.focuses(goalId),
    enabled: open,
  })
  const finish = (focusTitle: string, skipped: string[]) => {
    setOpen(false)
    setDone(skipped.length ? `Added to “${focusTitle}”; ${skipped.length} already in another focus` : `In “${focusTitle}”`)
  }
  const create = useWrite(() => api.createFocus(goalId, [pick]), (r) => finish(r.focus.title, r.skipped))
  const add = useWrite(
    (focusId: number) => api.addToFocus(focusId, [pick]),
    (r) => finish(r.focus.title, r.skipped),
  )
  useEffect(() => {
    if (!open) return
    const close = (e: MouseEvent) => box.current && !box.current.contains(e.target as Node) && setOpen(false)
    document.addEventListener('mousedown', close)
    return () => document.removeEventListener('mousedown', close)
  }, [open])
  useEffect(() => {
    if (!done) return
    const t = setTimeout(() => setDone(null), 4000)
    return () => clearTimeout(t)
  }, [done])

  if (compact && inFocus)
    return (
      <Link
        to="/"
        className="grid size-7 shrink-0 place-items-center rounded-sm text-primary-hover transition-colors duration-150 hover:bg-surface-2 hover:text-ink"
        aria-label={`${title} is in focus “${inFocus.title}”: open Now`}
        title={`In focus “${inFocus.title}”`}
      >
        <Crosshair size={15} aria-hidden strokeWidth={2.4} />
      </Link>
    )

  const openFocuses = (focuses.data ?? []).filter((f) => f.status === 'active' || f.status === 'proposed')
  const error = create.error ?? add.error
  const busy = create.isPending || add.isPending
  return (
    <span ref={box} className="relative inline-flex" onKeyDown={(e) => e.key === 'Escape' && setOpen(false)}>
      {compact ? (
        <IconButton
          label={`Focus on ${title}`}
          className="size-7 hover:text-primary-hover"
          aria-expanded={open}
          aria-controls={menuId}
          onClick={() => setOpen((o) => !o)}
        >
          <Crosshair size={15} aria-hidden />
        </IconButton>
      ) : (
        <Button aria-expanded={open} aria-controls={menuId} onClick={() => setOpen((o) => !o)}>
          <Crosshair size={14} aria-hidden /> Focus
        </Button>
      )}
      {open && (
        <span
          id={menuId}
          className="absolute top-full right-0 z-30 mt-1 w-72 rounded-md border border-hairline-strong bg-surface-1 p-1.5 text-left shadow-[0_8px_24px_-8px_rgb(0_0_0/0.25)]"
        >
          <span className="block px-2 pt-1 pb-1.5 text-caption text-ink-subtle">
            Focus on {pick.kind === 'topic' ? 'this topic' : `every topic in this ${pick.kind}`}
          </span>
          <button
            type="button"
            disabled={busy}
            onClick={() => create.mutate(undefined)}
            className="flex w-full items-center gap-2 rounded-sm px-2 py-1.5 text-body-sm text-primary-hover transition-colors duration-150 hover:bg-surface-2 hover:text-ink disabled:opacity-55"
          >
            <Plus size={14} aria-hidden /> New focus: {title}
          </button>
          {openFocuses.map((f) => (
            <button
              key={f.id}
              type="button"
              disabled={busy}
              onClick={() => add.mutate(f.id)}
              className="flex w-full items-baseline gap-2 rounded-sm px-2 py-1.5 text-left text-body-sm text-ink transition-colors duration-150 hover:bg-surface-2 disabled:opacity-55"
            >
              <span className="min-w-0 flex-1 truncate">Add to “{f.title}”</span>
              <span className="numerals shrink-0 text-caption text-ink-subtle">
                {f.done}/{f.total}
              </span>
            </button>
          ))}
          {focuses.isPending && <span className="block px-2 py-1.5 text-body-sm text-ink-subtle">Loading focuses…</span>}
          {error && (
            <span className="block px-2 py-1">
              <FormError error={error} />
            </span>
          )}
        </span>
      )}
      {done && !open && (
        <span
          role="status"
          className="absolute top-full right-0 z-20 mt-1 w-max max-w-64 rounded-md bg-surface-1 px-2.5 py-1.5 text-body-sm text-ink shadow-[0_8px_24px_-8px_rgb(0_0_0/0.25)]"
        >
          {done} ·{' '}
          <Link to="/" className="text-primary-hover underline underline-offset-2 hover:text-ink">
            open Now
          </Link>
        </span>
      )}
    </span>
  )
}
