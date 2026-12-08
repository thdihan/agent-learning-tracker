import { lineColor } from '../lib/lines'

/** A round, numbered line bullet, like a metro line sign. index is the module's 0-based position. */
export function LineBullet({ index, size = 'md', label }: { index: number; size?: 'sm' | 'md' | 'lg'; label?: string }) {
  const dims = size === 'lg' ? 'size-9 text-[1.0625rem]' : size === 'sm' ? 'size-5 text-[0.6875rem]' : 'size-7 text-[0.875rem]'
  return (
    <span
      className={`inline-grid shrink-0 place-items-center rounded-full font-display font-extrabold text-on-line tabular ${dims}`}
      style={{ backgroundColor: lineColor(index) }}
      {...(label ? { role: 'img', 'aria-label': label } : { 'aria-hidden': true })}
    >
      <span className="translate-y-[1px] leading-none">{index + 1}</span>
    </span>
  )
}
