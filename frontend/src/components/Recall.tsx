import type { Recall } from '../lib/api'

const RECALL_OPTIONS: { value: Recall; label: string; hint: string }[] = [
  { value: 'good', label: 'Good', hint: 'remembered it: the next revision comes later' },
  { value: 'hard', label: 'Hard', hint: 'with effort: the same gap again' },
  { value: 'forgot', label: 'Forgot', hint: 'back to tomorrow' },
]

/** Three buttons for how well a topic was remembered; the words carry the meaning, not colour. */
export function RecallButtons({
  onPick,
  disabled,
  label,
}: {
  onPick: (recall: Recall) => void
  disabled?: boolean
  label: string
}) {
  return (
    <div className="flex flex-wrap items-center gap-1.5" role="group" aria-label={label}>
      {RECALL_OPTIONS.map((o) => (
        <button
          key={o.value}
          type="button"
          disabled={disabled}
          title={o.hint}
          onClick={() => onPick(o.value)}
          className="h-8 rounded-full border border-hairline-strong bg-surface-1 px-3 text-body-sm font-medium text-ink-muted transition-colors duration-150 hover:border-primary hover:text-ink disabled:cursor-not-allowed disabled:opacity-55"
        >
          {o.label}
        </button>
      ))}
    </div>
  )
}
