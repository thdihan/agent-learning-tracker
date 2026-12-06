export function ProgressBar({ value, label, size = 'md' }: { value: number; label: string; size?: 'sm' | 'md' }) {
  const clamped = Math.max(0, Math.min(100, value))
  return (
    <div
      role="progressbar"
      aria-label={label}
      aria-valuemin={0}
      aria-valuemax={100}
      aria-valuenow={Math.round(clamped)}
      className={`w-full overflow-hidden rounded-full bg-surface-3 ${size === 'sm' ? 'h-1' : 'h-1.5'}`}
    >
      <div
        className="h-full rounded-full bg-primary transition-[width] duration-200 ease-out-quick"
        style={{ width: `${clamped}%` }}
      />
    </div>
  )
}
