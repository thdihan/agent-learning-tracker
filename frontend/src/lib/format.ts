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
