export const pct = (n: number) => `${Number.isInteger(n) ? n : n.toFixed(1)}%`

export const hours = (n: number) => `${Number.isInteger(n) ? n : n.toFixed(1)} h`

const rtf = new Intl.RelativeTimeFormat('en', { numeric: 'auto' })

export function relativeTime(iso: string): string {
  const seconds = (new Date(iso.endsWith('Z') || iso.includes('+') ? iso : `${iso}Z`).getTime() - Date.now()) / 1000
  const abs = Math.abs(seconds)
  if (abs < 60) return rtf.format(Math.round(seconds), 'second')
  if (abs < 3600) return rtf.format(Math.round(seconds / 60), 'minute')
  if (abs < 86400) return rtf.format(Math.round(seconds / 3600), 'hour')
  return rtf.format(Math.round(seconds / 86400), 'day')
}

/** Signed percentage-point change, e.g. "+2.5%". */
export const signedPct = (n: number) => `${n > 0 ? '+' : n < 0 ? '−' : ''}${pct(Math.abs(n))}`

/** A YYYY-MM-DD day as "Today", "Yesterday" or "Thu, Dec 3", relative to the learner's today. */
export function dayLabel(day: string, today: string): string {
  const toUtc = (d: string) => Date.UTC(+d.slice(0, 4), +d.slice(5, 7) - 1, +d.slice(8, 10))
  const diff = Math.round((toUtc(today) - toUtc(day)) / 86400000)
  if (diff === 0) return 'Today'
  if (diff === 1) return 'Yesterday'
  const date = new Date(toUtc(day))
  const sameYear = day.slice(0, 4) === today.slice(0, 4)
  return date.toLocaleDateString(undefined, {
    weekday: 'short',
    month: 'short',
    day: 'numeric',
    year: sameYear ? undefined : 'numeric',
    timeZone: 'UTC',
  })
}

export const minutes = (n: number) => (n >= 60 && n % 60 === 0 ? `${n / 60} h` : n > 60 ? `${Math.floor(n / 60)} h ${n % 60} min` : `${n} min`)

/** "Sunday, December 6" for a YYYY-MM-DD day. */
export const longDay = (day: string) =>
  new Date(`${day}T00:00:00Z`).toLocaleDateString(undefined, { weekday: 'long', month: 'long', day: 'numeric', timeZone: 'UTC' })

/** The header already shows the title, so drop a leading "# Title" that repeats it. */
export function stripTitle(markdown: string, title: string): string {
  const m = /^\s*#\s+(.+)\n/.exec(markdown)
  return m && m[1].trim().toLowerCase() === title.trim().toLowerCase() ? markdown.slice(m[0].length) : markdown
}

/** "Dec 6" for a YYYY-MM-DD day. */
export const shortDay = (iso: string) =>
  new Date(`${iso}T00:00:00Z`).toLocaleDateString(undefined, { month: 'short', day: 'numeric', timeZone: 'UTC' })
