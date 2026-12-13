import { useMutation, useQueryClient } from '@tanstack/react-query'
import { useState } from 'react'
import type { Proposal } from '../lib/api'
import { api } from '../lib/api'
import { hours, pct, relativeTime } from '../lib/format'

const KIND_LABEL: Record<Proposal['kind'], string> = {
  new: 'New topics',
  deepen: 'Go deeper',
  gap: 'Missing prerequisite',
  adjust: 'Adjustment',
  replan: 'Re-plan',
}

function Impact({ p }: { p: Proposal }) {
  if (p.coverage_before == null || p.coverage_after == null) return null
  const hoursChange = (p.hours_total_after ?? 0) - (p.hours_total_before ?? 0)
  const why =
    hoursChange > 0
      ? `the goal grows by ${hours(hoursChange)}`
      : hoursChange < 0
        ? `the goal shrinks by ${hours(-hoursChange)}`
        : 'total hours stay the same'
  return (
    <p className="text-body-sm text-ink-subtle tabular">
      Coverage {pct(p.coverage_before)} → <span className="text-ink-muted">{pct(p.coverage_after)}</span>, because {why}
      {p.hours_total_after != null && ` (${hours(p.hours_total_after)} in total)`}.
    </p>
  )
}

export function ProposalItem({ p }: { p: Proposal }) {
  const queryClient = useQueryClient()
  const [error, setError] = useState<string | null>(null)
  const mutation = useMutation({
    mutationFn: (approve: boolean) => api.resolveProposal(p.id, approve),
    onSuccess: () => {
      setError(null)
      void queryClient.invalidateQueries()
    },
    onError: (err: Error) => setError(err.message),
  })

  return (
    <li className="rounded-lg border border-hairline bg-surface-1 p-5">
      <div className="flex flex-wrap items-baseline justify-between gap-x-4 gap-y-1">
        <h3 className="text-heading text-ink">{p.title}</h3>
        <span className="text-caption text-ink-subtle">
          {KIND_LABEL[p.kind]} · {relativeTime(p.created_at)}
        </span>
      </div>
      <p className="mt-1.5 max-w-[68ch] text-body text-ink-muted">{p.reason}</p>
      <ul className="mt-3 space-y-1 text-body-sm text-ink-muted" aria-label="Changes">
        {p.changes.map((line) => (
          <li key={line} className="flex gap-2">
            <span aria-hidden className="text-ink-tertiary">
              –
            </span>
            {line}
          </li>
        ))}
      </ul>
      <div className="mt-3">
        <Impact p={p} />
      </div>
      <div className="mt-4 flex flex-wrap items-center gap-2">
        <button
          type="button"
          disabled={mutation.isPending}
          onClick={() => mutation.mutate(true)}
          className="h-8 rounded-md bg-primary px-3 text-body-sm font-medium text-on-primary transition-colors duration-150 hover:bg-primary-hover disabled:opacity-60"
        >
          Approve
        </button>
        <button
          type="button"
          disabled={mutation.isPending}
          onClick={() => mutation.mutate(false)}
          className="h-8 rounded-md border border-hairline bg-surface-2 px-3 text-body-sm font-medium text-ink transition-colors duration-150 hover:border-hairline-strong disabled:opacity-60"
        >
          Reject
        </button>
        <span className="text-caption text-ink-subtle">Or tell your agent, with your reason.</span>
      </div>
      {error && (
        <p role="alert" className="mt-3 text-body-sm text-danger">
          {error}
        </p>
      )}
    </li>
  )
}
