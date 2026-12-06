import { CalendarCheck, ChartLine, History, Map as MapIcon, NotebookPen, ScrollText } from 'lucide-react'
import { useQuery } from '@tanstack/react-query'
import { type ReactNode, useEffect } from 'react'
import { NavLink, useLocation } from 'react-router-dom'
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
  const { pathname } = useLocation()
  useEffect(() => {
    const screen = NAV.find((n) => (n.to === '/' ? pathname === '/' : pathname.startsWith(n.to)))
    document.title = screen ? `${screen.label} · Learning Tracker` : 'Learning Tracker'
  }, [pathname])

  return (
    <div className="flex min-h-dvh flex-col md:flex-row">
      <a href="#main" className="skip-link">
        Skip to content
      </a>
      <aside className="flex shrink-0 flex-col border-hairline bg-canvas md:sticky md:top-0 md:h-dvh md:w-[232px] md:border-r">
        <div className="flex h-14 items-center gap-2.5 px-5 md:px-4">
          <img src="/favicon.svg" alt="" className="size-6" />
          <span className="text-body font-semibold tracking-[-0.01em]">Learning Tracker</span>
          <LiveDot live={live} className="ml-auto md:hidden" />
        </div>
        {/* Sidebar on wide screens; a bottom tab bar on phones, where six labels would not fit across. */}
        <nav
          aria-label="Main"
          className="fixed inset-x-0 bottom-0 z-40 grid grid-cols-6 border-t border-hairline bg-canvas/95 px-1 pb-[env(safe-area-inset-bottom)] backdrop-blur-sm md:static md:flex md:flex-col md:gap-0.5 md:border-0 md:bg-canvas md:px-2 md:pb-2 md:backdrop-blur-none"
        >
          {NAV.map(({ to, label, icon: Icon }) => (
            <NavLink
              key={to}
              to={to}
              end={to === '/'}
              className={({ isActive }) =>
                `relative flex h-14 flex-col items-center justify-center gap-1 rounded-sm text-[0.6875rem] transition-colors duration-150 md:h-8 md:flex-row md:justify-start md:gap-2.5 md:px-2.5 md:text-body-sm ${
                  isActive ? 'text-ink md:bg-surface-2' : 'text-ink-subtle hover:text-ink-muted md:hover:bg-surface-1'
                }`
              }
            >
              <Icon size={18} strokeWidth={1.75} aria-hidden className="md:size-4" />
              {label}
              {to === '/changes' && waiting > 0 && (
                <span
                  className="absolute top-1.5 left-[calc(50%+4px)] min-w-4 rounded-full bg-primary px-1 text-center text-[0.625rem] leading-4 text-on-primary tabular md:static md:ml-auto md:min-w-5 md:px-1.5 md:text-caption md:leading-5"
                  aria-label={`${waiting} waiting for approval`}
                >
                  {waiting}
                </span>
              )}
            </NavLink>
          ))}
        </nav>
        <div className="mt-auto hidden items-center gap-2 px-4 py-4 text-caption text-ink-subtle md:flex" aria-live="polite">
          <LiveDot live={live} decorative />
          {LIVE_COPY[live]}
        </div>
      </aside>
      <main id="main" tabIndex={-1} className="min-w-0 flex-1 px-5 pb-24 outline-none md:px-10 md:pb-16">
        {children}
      </main>
    </div>
  )
}

function LiveDot({ live, className = '', decorative = false }: { live: LiveState; className?: string; decorative?: boolean }) {
  return (
    <span
      className={`size-1.5 shrink-0 rounded-full ${live === 'live' ? 'bg-success' : live === 'offline' ? 'bg-danger' : 'bg-ink-tertiary'} ${className}`}
      {...(decorative
        ? { 'aria-hidden': true }
        : { role: 'img', 'aria-label': `Live updates: ${LIVE_COPY[live].toLowerCase()}` })}
    />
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
