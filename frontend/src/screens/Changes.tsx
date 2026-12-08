import { useQuery } from '@tanstack/react-query'
import { Undo2 } from 'lucide-react'
import { useState } from 'react'
import { Button, FormError } from '../components/Form'
import { ScreenHeader } from '../components/Layout'
import { ProposalItem } from '../components/Proposals'
import { EmptyState, ErrorState, SkeletonRows } from '../components/States'
import { type Actor, api } from '../lib/api'
import { useWrite } from '../lib/useWrite'
import { relativeTime } from '../lib/format'

export function ChangesScreen() {
  const actions = useQuery({ queryKey: ['actions'], queryFn: () => api.actions(100) })
  const waiting = useQuery({ queryKey: ['proposals', 'proposed'], queryFn: () => api.proposals('proposed') })
  const open = waiting.data ?? []
  return (
    <>
      <ScreenHeader title="Changes" />
      <div className="max-w-[880px]">
        {open.length > 0 && (
          <section aria-labelledby="waiting" className="pt-8">
            <h2 id="waiting" className="text-heading text-ink">
              Waiting for your approval
            </h2>
            <p className="mt-1 text-body-sm text-ink-subtle">
              Your roadmap changes only when you approve. Approving creates a new version of the goal.
            </p>
            <ol className="mt-4 space-y-3">
              {open.map((p) => (
                <ProposalItem key={p.id} p={p} />
              ))}
            </ol>
          </section>
        )}
        <h2 className={`${open.length ? 'pt-10' : 'pt-8'} text-heading text-ink`}>History</h2>
        <p className="mt-1 text-body-sm text-ink-subtle">
          Every change made by you, your agent or Plan with AI, newest first.
        </p>
        <UndoPanel />
        {actions.isPending ? (
          <SkeletonRows rows={6} />
        ) : actions.isError ? (
          <ErrorState error={actions.error} onRetry={() => void actions.refetch()} />
        ) : actions.data.length === 0 ? (
          <EmptyState
            title="Nothing has changed yet"
            body="When your agent creates a goal, edits the roadmap or writes notes, each step is recorded here."
            phrase="Show me my learning goals."
          />
        ) : (
          <ol className="mt-4 border-t border-hairline">
            {actions.data.map((a) => (
              <li key={a.id} className="grid grid-cols-[1fr_auto] gap-x-4 border-b border-hairline py-3 md:grid-cols-[64px_1fr_180px_110px]">
                <ActorTag actor={a.actor} className="hidden md:inline-flex" />
                <span className="flex min-w-0 flex-wrap items-baseline gap-x-2 text-body">
                  <ActorTag actor={a.actor} className="md:hidden" />
                  <span className={a.undone_at ? 'text-ink-subtle' : 'text-ink-muted'}>
                    {a.summary}
                  </span>
                  {a.undone_at && (
                    <span className="inline-flex items-center gap-1 rounded-xs border border-hairline px-1.5 text-caption text-ink-subtle">
                      <Undo2 size={12} aria-hidden /> Undone
                    </span>
                  )}
                </span>
                <code className="hidden wrap-anywhere text-ink-subtle md:block">{a.tool}</code>
                <time dateTime={a.created_at} className="text-right text-body-sm text-ink-subtle tabular">
                  {relativeTime(a.created_at)}
                </time>
              </li>
            ))}
          </ol>
        )}
      </div>
    </>
  )
}

const ACTOR_LABEL: Record<Actor, string> = { you: 'You', agent: 'Agent', ai: 'AI plan' }

function ActorTag({ actor, className = '' }: { actor: Actor; className?: string }) {
  return (
    <span
      className={`h-6 w-fit items-center rounded-full px-2 text-caption font-semibold ${
        actor === 'you' ? 'bg-rail text-rail-ink' : 'border border-hairline-strong text-ink-subtle'
      } ${className}`}
    >
      {ACTOR_LABEL[actor] ?? actor}
    </span>
  )
}

/** Undo the newest change, after seeing exactly which one it is. */
function UndoPanel() {
  const preview = useQuery({ queryKey: ['undo-preview'], queryFn: api.undoPreview })
  const [confirming, setConfirming] = useState(false)
  const undo = useWrite((id: number) => api.undo(id), () => setConfirming(false))
  const p = preview.data
  if (!p?.action) return null
  return (
    <div className="mt-4 flex flex-wrap items-center gap-x-4 gap-y-2 rounded-md border border-hairline bg-surface-1 px-4 py-3">
      <p className="min-w-0 flex-1 text-body-sm text-ink-muted">
        <span className="font-semibold text-ink">Newest change:</span> {p.action.summary}
        {!p.undoable && p.reason && <span className="block text-ink-subtle">{p.reason}</span>}
      </p>
      {p.undoable &&
        (confirming ? (
          <span className="flex items-center gap-2">
            <Button variant="primary" disabled={undo.isPending} onClick={() => undo.mutate(p.action!.id)}>
              {undo.isPending ? 'Undoing…' : 'Yes, undo it'}
            </Button>
            <Button variant="quiet" onClick={() => setConfirming(false)}>
              Keep it
            </Button>
          </span>
        ) : (
          <Button onClick={() => setConfirming(true)}>
            <Undo2 size={15} aria-hidden /> Undo
          </Button>
        ))}
      <div className="basis-full empty:hidden">
        <FormError error={undo.error} />
      </div>
    </div>
  )
}
