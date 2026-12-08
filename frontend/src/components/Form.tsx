import { ArrowDown, ArrowUp, Plus, X } from 'lucide-react'
import { type ButtonHTMLAttributes, type InputHTMLAttributes, type ReactNode, type TextareaHTMLAttributes, useId } from 'react'

/** Shared controls for the learner's own edits. Standard controls, Transit tokens. */

type Variant = 'primary' | 'secondary' | 'quiet' | 'danger'
const VARIANT: Record<Variant, string> = {
  primary: 'h-9 rounded-md bg-primary px-3.5 font-medium text-on-primary hover:bg-primary-hover',
  secondary:
    'h-9 rounded-full border border-hairline-strong bg-surface-1 px-4 font-medium text-ink-muted hover:border-ink-subtle hover:text-ink',
  quiet: 'h-8 rounded-sm px-2 text-ink-subtle hover:bg-surface-2 hover:text-ink',
  danger: 'h-9 rounded-md bg-danger px-3.5 font-medium text-on-primary hover:opacity-90',
}

export function Button({
  variant = 'secondary',
  className = '',
  children,
  ...props
}: ButtonHTMLAttributes<HTMLButtonElement> & { variant?: Variant }) {
  return (
    <button
      type="button"
      {...props}
      className={`inline-flex shrink-0 items-center justify-center gap-1.5 text-body-sm transition-colors duration-150 disabled:cursor-not-allowed disabled:opacity-55 ${VARIANT[variant]} ${className}`}
    >
      {children}
    </button>
  )
}

const CONTROL =
  'w-full rounded-md border border-hairline-strong bg-surface-1 px-3 text-body text-ink placeholder:text-ink-subtle hover:border-ink-subtle focus:border-primary'

export function Field({ label, hint, children, id }: { label: string; hint?: ReactNode; children: ReactNode; id: string }) {
  return (
    <div className="min-w-0">
      <label htmlFor={id} className="block text-body-sm font-medium text-ink">
        {label}
      </label>
      {children}
      {hint && <p className="mt-1 text-caption text-ink-subtle">{hint}</p>}
    </div>
  )
}

export function TextInput({
  label,
  hint,
  className = '',
  ...props
}: InputHTMLAttributes<HTMLInputElement> & { label: string; hint?: ReactNode }) {
  const id = useId()
  return (
    <Field label={label} hint={hint} id={id}>
      <input id={id} {...props} className={`mt-1.5 h-9 ${CONTROL} ${className}`} />
    </Field>
  )
}

export function TextArea({
  label,
  hint,
  className = '',
  rows = 3,
  ...props
}: TextareaHTMLAttributes<HTMLTextAreaElement> & { label: string; hint?: ReactNode }) {
  const id = useId()
  return (
    <Field label={label} hint={hint} id={id}>
      <textarea id={id} rows={rows} {...props} className={`mt-1.5 py-2 leading-relaxed ${CONTROL} ${className}`} />
    </Field>
  )
}

export function Select<T extends string>({
  label,
  value,
  options,
  onChange,
}: {
  label: string
  value: T
  options: readonly { value: T; label: string }[]
  onChange: (v: T) => void
}) {
  const id = useId()
  return (
    <Field label={label} id={id}>
      <select id={id} value={value} onChange={(e) => onChange(e.target.value as T)} className={`mt-1.5 h-9 ${CONTROL}`}>
        {options.map((o) => (
          <option key={o.value} value={o.value}>
            {o.label}
          </option>
        ))}
      </select>
    </Field>
  )
}

/** An editable list of short texts: steps, concepts, outcomes. */
export function ListEditor({
  label,
  items,
  onChange,
  addLabel,
  placeholder,
  hint,
  numbered = false,
}: {
  label: string
  items: string[]
  onChange: (items: string[]) => void
  addLabel: string
  placeholder?: string
  hint?: ReactNode
  numbered?: boolean
}) {
  const id = useId()
  const set = (i: number, v: string) => onChange(items.map((x, j) => (j === i ? v : x)))
  const move = (i: number, d: -1 | 1) => {
    const next = [...items]
    ;[next[i], next[i + d]] = [next[i + d], next[i]]
    onChange(next)
  }
  return (
    <fieldset className="min-w-0">
      <legend id={id} className="text-body-sm font-medium text-ink">
        {label}
      </legend>
      {hint && <p className="mt-0.5 text-caption text-ink-subtle">{hint}</p>}
      <ol className="mt-1.5 space-y-1.5">
        {items.map((item, i) => (
          <li key={i} className="flex items-center gap-1">
            {numbered && <span className="w-5 shrink-0 text-right numerals text-body-sm text-ink-subtle">{i + 1}</span>}
            <input
              value={item}
              onChange={(e) => set(i, e.target.value)}
              placeholder={placeholder}
              aria-label={`${label} ${i + 1}`}
              className={`h-9 ${CONTROL}`}
            />
            <IconButton label={`Move ${label.toLowerCase()} ${i + 1} up`} disabled={i === 0} onClick={() => move(i, -1)}>
              <ArrowUp size={15} aria-hidden />
            </IconButton>
            <IconButton
              label={`Move ${label.toLowerCase()} ${i + 1} down`}
              disabled={i === items.length - 1}
              onClick={() => move(i, 1)}
            >
              <ArrowDown size={15} aria-hidden />
            </IconButton>
            <IconButton label={`Remove ${label.toLowerCase()} ${i + 1}`} onClick={() => onChange(items.filter((_, j) => j !== i))}>
              <X size={15} aria-hidden />
            </IconButton>
          </li>
        ))}
      </ol>
      <Button variant="quiet" className="mt-1" onClick={() => onChange([...items, ''])}>
        <Plus size={14} aria-hidden /> {addLabel}
      </Button>
    </fieldset>
  )
}

export function IconButton({
  label,
  children,
  className = '',
  ...props
}: ButtonHTMLAttributes<HTMLButtonElement> & { label: string }) {
  return (
    <button
      type="button"
      aria-label={label}
      title={label}
      {...props}
      className={`grid size-8 shrink-0 place-items-center rounded-sm text-ink-subtle transition-colors duration-150 hover:bg-surface-2 hover:text-ink disabled:pointer-events-none disabled:opacity-35 ${className}`}
    >
      {children}
    </button>
  )
}

export function FormError({ error }: { error: Error | null | undefined }) {
  if (!error) return null
  return (
    <p role="alert" className="text-body-sm text-danger">
      {error.message}
    </p>
  )
}

/** Soft advice the learner may ignore (the agent gets these as refusals). */
export function Warnings({ items }: { items: string[] }) {
  if (!items.length) return null
  return (
    <ul className="space-y-0.5 text-body-sm text-warning" aria-label="Suggestions">
      {items.map((w) => (
        <li key={w}>{w}</li>
      ))}
    </ul>
  )
}
