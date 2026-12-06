import { useQuery } from '@tanstack/react-query'
import { ScreenHeader } from '../components/Layout'
import { ProposalItem } from '../components/Proposals'
import { EmptyState, ErrorState, SkeletonRows } from '../components/States'
import { api } from '../lib/api'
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
          Every change made through your agent or this dashboard, newest first.
        </p>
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
              <li key={a.id} className="grid grid-cols-[1fr_auto] gap-x-4 border-b border-hairline py-3 md:grid-cols-[1fr_180px_110px]">
                <span className="text-body text-ink-muted">{a.summary}</span>
                <code className="hidden truncate text-ink-subtle md:block">{a.tool}</code>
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
