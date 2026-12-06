import { CalendarCheck, ChartLine, History, Map as MapIcon, NotebookPen, ScrollText } from 'lucide-react'
import { useQuery } from '@tanstack/react-query'
import type { ReactNode } from 'react'
import { NavLink } from 'react-router-dom'
import { api } from '../lib/api'
import type { LiveState } from '../lib/useLiveUpdates'

const NAV = [
  { to: '/today', label: 'Today', icon: CalendarCheck },
  { to: '/', label: 'Roadmap', icon: MapIcon },
  { to: '/progress', label: 'Progress', icon: ChartLine },
  { to: '/logs', label: 'Logs', icon: ScrollText },
  { to: '/notes', label: 'Notes', icon: NotebookPen },
  { to: '/changes', label: 'Changes', icon: History },
] as const

const LIVE_COPY: Record<LiveState, string> = {
  live: 'Live',
  connecting: 'Connecting',
  offline: 'Offline',
}

export function Layout({ live, children }: { live: LiveState; children: ReactNode }) {
  const goals = useQuery({ queryKey: ['goals'], queryFn: api.goals })
  const waiting = (goals.data ?? []).reduce((sum, g) => sum + g.open_proposals, 0)
  return (
    <div className="flex min-h-dvh flex-col md:flex-row">
      <aside className="flex shrink-0 flex-col border-hairline bg-canvas md:sticky md:top-0 md:h-dvh md:w-[232px] md:border-r">
        <div className="flex h-14 items-center gap-2.5 px-4">
          <img src="/favicon.svg" alt="" className="size-6" />
          <span className="text-body font-semibold tracking-[-0.01em]">Learning Tracker</span>
        </div>
        <nav aria-label="Main" className="flex gap-0.5 overflow-x-auto px-2 pb-2 md:flex-col md:overflow-visible">
          {NAV.map(({ to, label, icon: Icon }) => (
            <NavLink
              key={to}
              to={to}
              end={to === '/'}
              className={({ isActive }) =>
                `flex h-8 shrink-0 items-center gap-2.5 rounded-sm px-2.5 text-body-sm transition-colors duration-150 ${
                  isActive ? 'bg-surface-2 text-ink' : 'text-ink-subtle hover:bg-surface-1 hover:text-ink-muted'
                }`
              }
            >
              <Icon size={16} strokeWidth={1.75} aria-hidden />
              {label}
              {to === '/changes' && waiting > 0 && (
                <span
                  className="ml-auto min-w-5 rounded-full bg-primary px-1.5 text-center text-caption leading-5 text-on-primary tabular"
                  aria-label={`${waiting} waiting for approval`}
                >
                  {waiting}
                </span>
              )}
            </NavLink>
          ))}
        </nav>
        <div className="mt-auto hidden items-center gap-2 px-4 py-4 text-caption text-ink-subtle md:flex" aria-live="polite">
          <span
            className={`size-1.5 rounded-full ${live === 'live' ? 'bg-success' : live === 'offline' ? 'bg-danger' : 'bg-ink-tertiary'}`}
            aria-hidden
          />
          {LIVE_COPY[live]}
        </div>
      </aside>
      <main className="min-w-0 flex-1 px-5 pb-16 md:px-10">{children}</main>
    </div>
  )
}

export function ScreenHeader({ title, children }: { title: string; children?: ReactNode }) {
  return (
    <header className="flex min-h-14 flex-wrap items-center justify-between gap-3 border-b border-hairline py-3">
      <h1 className="text-title text-ink">{title}</h1>
      {children}
    </header>
  )
}
