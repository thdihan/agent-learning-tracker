import { useQuery } from '@tanstack/react-query'
import { CalendarDays, Check, Copy, RefreshCw, Trash2 } from 'lucide-react'
import { useState } from 'react'
import { api } from '../lib/api'
import { useWrite } from '../lib/useWrite'
import { Button, FormError } from './Form'

/**
 * A private link calendar apps subscribe to: day plans, target dates and revisions due. The link is
 * shown once when made; making a new one ends the old one.
 */
export function CalendarSection() {
  const info = useQuery({ queryKey: ['calendar-key'], queryFn: api.calendarKey })
  const [link, setLink] = useState<string | null>(null)
  const [copied, setCopied] = useState(false)
  const make = useWrite(() => api.newCalendarKey(), (r) => setLink(r.path ? `${window.location.origin}${r.path}` : null))
  const revoke = useWrite(() => api.revokeCalendarKey(), () => setLink(null))
  const exists = info.data?.exists
  return (
    <section aria-labelledby="calendar-heading" className="border-t border-hairline pt-8">
      <h2 id="calendar-heading" className="text-heading text-ink">
        Calendar
      </h2>
      <p className="mt-1 max-w-[68ch] text-body-sm text-ink-subtle">
        Add your day plans, target dates and revisions due to Google Calendar, Apple Calendar or Outlook with a private
        link. It is read-only, and anyone with the link can read it, so keep it to yourself. Calendar apps refresh it
        every few hours.
      </p>
      {link ? (
        <div className="mt-4 rounded-md border border-hairline bg-surface-1 p-4">
          <p className="text-body-sm text-ink">Copy this link now: it is shown only once.</p>
          <div className="mt-2 flex flex-wrap items-center gap-2">
            <code className="min-w-0 flex-1 break-all rounded-sm bg-surface-2 px-2 py-1.5 text-caption text-ink">{link}</code>
            <Button
              onClick={() => {
                void navigator.clipboard?.writeText(link)
                setCopied(true)
              }}
            >
              {copied ? <Check size={14} aria-hidden /> : <Copy size={14} aria-hidden />}
              {copied ? 'Copied' : 'Copy link'}
            </Button>
          </div>
          <p className="mt-2 text-caption text-ink-subtle">
            In your calendar app, choose “Subscribe to calendar” or “From URL” and paste it.
          </p>
        </div>
      ) : exists ? (
        <p className="mt-4 text-body-sm text-ink-muted">
          A link is active (<code>{info.data?.hint}…</code>). Lost it? Make a new one; the old link stops working.
        </p>
      ) : null}
      <div className="mt-4 flex flex-wrap gap-2">
        <Button variant={exists ? 'secondary' : 'primary'} onClick={() => make.mutate(undefined)} disabled={make.isPending}>
          {exists ? <RefreshCw size={14} aria-hidden /> : <CalendarDays size={14} aria-hidden />}
          {exists ? 'Make a new link' : 'Make a calendar link'}
        </Button>
        {exists && (
          <Button variant="quiet" onClick={() => revoke.mutate(undefined)} disabled={revoke.isPending}>
            <Trash2 size={14} aria-hidden /> Turn off
          </Button>
        )}
      </div>
      <FormError error={make.error ?? revoke.error ?? info.error} />
    </section>
  )
}
