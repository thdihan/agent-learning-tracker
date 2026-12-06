import { useQuery } from '@tanstack/react-query'
import { ScreenHeader } from '../components/Layout'
import { EmptyState, ErrorState, SkeletonRows } from '../components/States'
import { api } from '../lib/api'
import { relativeTime } from '../lib/format'

export function ChangesScreen() {
  const actions = useQuery({ queryKey: ['actions'], queryFn: () => api.actions(100) })
  return (
    <>
      <ScreenHeader title="Changes" />
      <div className="max-w-[880px]">
        <p className="pt-6 text-body-sm text-ink-subtle">
          Every change your agent makes, newest first. Proposals for your approval will appear above this list.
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
