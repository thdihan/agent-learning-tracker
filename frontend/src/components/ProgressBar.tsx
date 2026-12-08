export function ProgressBar({
  value,
  label,
  size = 'md',
  color,
}: {
  value: number
  label: string
  size?: 'sm' | 'md'
  color?: string
}) {
  const clamped = Math.max(0, Math.min(100, value))
  return (
    <div
      role="progressbar"
      aria-label={label}
      aria-valuemin={0}
      aria-valuemax={100}
      aria-valuenow={Math.round(clamped)}
      className={`w-full overflow-hidden rounded-full bg-surface-3 ${size === 'sm' ? 'h-1.5' : 'h-2.5'}`}
    >
      <div
        className="h-full rounded-full bg-primary transition-[width] duration-300 ease-out-quick"
        style={{ width: `${clamped}%`, ...(color ? { backgroundColor: color } : {}) }}
      />
    </div>
  )
}
