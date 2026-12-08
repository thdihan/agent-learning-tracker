import { Check, Copy } from 'lucide-react'
import { type ReactNode, useState } from 'react'

/** Empty states say what to do next, and the phrase to give an agent for the same job. */
export function EmptyState({
  title,
  body,
  phrase,
  children,
}: {
  title: string
  body: ReactNode
  phrase?: string
  /** What the learner can do by hand, shown before the agent phrase. */
  children?: ReactNode
}) {
  return (
    <div className="max-w-[56ch] py-10">
      <h2 className="text-heading text-ink">{title}</h2>
      <p className="mt-1.5 text-body text-ink-subtle">{body}</p>
      {children && <div className="mt-4">{children}</div>}
      {phrase && <AgentPhrase phrase={phrase} />}
    </div>
  )
}

export function AgentPhrase({ phrase }: { phrase: string }) {
  const [copied, setCopied] = useState(false)
  return (
    <div className="mt-4 flex items-start gap-2 rounded-md border border-hairline bg-surface-1 p-3">
      <code className="flex-1 whitespace-pre-wrap text-ink-muted">{phrase}</code>
      <button
        type="button"
        onClick={() => {
          void navigator.clipboard?.writeText(phrase)
          setCopied(true)
          setTimeout(() => setCopied(false), 1500)
        }}
        className="inline-flex h-7 items-center gap-1.5 rounded-sm px-2 text-caption text-ink-subtle transition-colors duration-150 hover:bg-surface-2 hover:text-ink"
        aria-label="Copy phrase"
      >
        {copied ? <Check size={14} aria-hidden /> : <Copy size={14} aria-hidden />}
        {copied ? 'Copied' : 'Copy'}
      </button>
    </div>
  )
}

export function ErrorState({ error, onRetry }: { error: Error; onRetry: () => void }) {
  const unauthorized = 'status' in error && (error as { status: number }).status === 401
  return (
    <div className="max-w-[56ch] py-10" role="alert">
      <h2 className="text-heading text-ink">{unauthorized ? 'This server needs a token' : 'Could not reach the tracker'}</h2>
      <p className="mt-1.5 text-body text-ink-subtle">
        {unauthorized
          ? 'Open the dashboard once with ?token=<your LT_API_TOKEN> added to the address. It is remembered after that.'
          : `${error.message}. Check that the server is running, then try again.`}
      </p>
      {!unauthorized && (
        <button
          type="button"
          onClick={onRetry}
          className="mt-4 h-8 rounded-md border border-hairline bg-surface-2 px-3 text-body-sm font-medium text-ink transition-colors duration-150 hover:border-hairline-strong"
        >
          Try again
        </button>
      )}
    </div>
  )
}

export function SkeletonRows({ rows = 4 }: { rows?: number }) {
  return (
    <div className="space-y-3 py-6" aria-busy="true" aria-label="Loading">
      {Array.from({ length: rows }, (_, i) => (
        <div key={i} className="skeleton h-10" style={{ width: `${92 - i * 9}%` }} />
      ))}
    </div>
  )
}
