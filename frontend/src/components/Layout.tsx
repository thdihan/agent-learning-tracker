import { ChartLine, Crosshair, History, LogOut, Map as MapIcon, NotebookPen, ScrollText, Settings } from 'lucide-react'
import { useMutation, useQuery } from '@tanstack/react-query'
import { type ReactNode, useEffect } from 'react'
import { NavLink, useLocation } from 'react-router-dom'
import { api, authApi } from '../lib/api'
import { useAdoptSession, useSession } from '../lib/session'
import type { LiveState } from '../lib/useLiveUpdates'

const NAV = [
  { to: '/', label: 'Now', icon: Crosshair },
  { to: '/roadmap', label: 'Roadmap', icon: MapIcon },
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
    const label = screen?.label ?? (pathname.startsWith('/settings') ? 'Settings' : null)
    document.title = label ? `${label} · Learning Tracker` : 'Learning Tracker'
  }, [pathname])

  return (
    <div className="flex min-h-dvh flex-col md:flex-row">
      <a href="#main" className="skip-link">
        Skip to content
      </a>
      <aside className="flex shrink-0 flex-col bg-rail text-rail-ink md:sticky md:top-0 md:h-dvh md:w-[236px]">
        <div className="flex h-14 items-center gap-2.5 px-5 md:h-16 md:px-4">
          <img src="/favicon.svg" alt="" className="size-7" />
          <span className="font-display text-[1.0625rem] font-extrabold tracking-[-0.01em]">Learning Tracker</span>
          <LiveDot live={live} className="ml-auto md:hidden" />
          {/* Phones: the bottom bar is full, so Settings sits here. */}
          <NavLink
            to="/settings"
            aria-label="Settings"
            title="Settings"
            className={({ isActive }) =>
              `grid size-9 place-items-center rounded-md md:hidden ${isActive ? 'bg-rail-2 text-signal' : 'text-rail-subtle hover:text-rail-ink'}`
            }
          >
            <Settings size={18} aria-hidden />
          </NavLink>
        </div>
        {/* Sidebar on wide screens; a bottom tab bar on phones, where six labels would not fit across. */}
        <nav
          aria-label="Main"
          className="fixed inset-x-0 bottom-0 z-40 grid grid-cols-6 bg-rail px-1 pb-[env(safe-area-inset-bottom)] md:static md:flex md:flex-col md:gap-1 md:px-3 md:pb-2"
        >
          {NAV.map(({ to, label, icon: Icon }) => (
            <NavLink
              key={to}
              to={to}
              end={to === '/'}
              className={({ isActive }) =>
                `group relative flex h-14 flex-col items-center justify-center gap-1 rounded-md text-[0.6875rem] font-medium transition-colors duration-150 md:h-9 md:flex-row md:justify-start md:gap-3 md:px-3 md:text-body-sm ${
                  isActive ? 'text-rail-ink md:bg-rail-2' : 'text-rail-subtle hover:text-rail-ink md:hover:bg-rail-2/60'
                }`
              }
            >
              {({ isActive }) => (
                <>
                  <Icon size={18} strokeWidth={isActive ? 2.25 : 1.75} aria-hidden className={`md:size-[17px] ${isActive ? 'text-signal' : ''}`} />
                  {label}
                  {to === '/changes' && waiting > 0 && (
                    <span
                      className="absolute top-1.5 left-[calc(50%+4px)] min-w-4 rounded-full bg-signal px-1 text-center text-[0.625rem] leading-4 font-bold text-on-signal tabular md:static md:ml-auto md:min-w-5 md:px-1.5 md:text-caption md:leading-5"
                      aria-label={`${waiting} waiting for approval`}
                    >
                      {waiting}
                    </span>
                  )}
                </>
              )}
            </NavLink>
          ))}
        </nav>
        <NavLink
          to="/settings"
          className={({ isActive }) =>
            `mx-3 mt-auto hidden h-9 items-center gap-3 rounded-md px-3 text-body-sm font-medium transition-colors duration-150 md:flex ${
              isActive ? 'bg-rail-2 text-rail-ink' : 'text-rail-subtle hover:bg-rail-2/60 hover:text-rail-ink'
            }`
          }
        >
          {({ isActive }) => (
            <>
              <Settings size={17} strokeWidth={isActive ? 2.25 : 1.75} aria-hidden className={isActive ? 'text-signal' : ''} />
              Settings
            </>
          )}
        </NavLink>
        <Account />
        <div className="hidden items-center gap-2 px-5 py-5 text-caption text-rail-subtle md:flex" aria-live="polite">
          <LiveDot live={live} decorative />
          {LIVE_COPY[live]}
        </div>
      </aside>
      <main id="main" tabIndex={-1} className="min-w-0 flex-1 px-5 pb-24 outline-none md:px-12 md:pb-16">
        {children}
      </main>
    </div>
  )
}

/** Who is signed in, and the way out. Only with accounts on. */
function Account() {
  const session = useSession()
  const adopt = useAdoptSession()
  const logout = useMutation({ mutationFn: authApi.logout, onSuccess: adopt })
  const user = session.data?.user
  if (!user) return null
  return (
    <div className="mx-3 mt-2 hidden items-center gap-2 rounded-md border border-rail-2 px-3 py-2 md:flex">
      <span className="min-w-0 flex-1">
        <span className="block truncate text-body-sm font-medium text-rail-ink">{user.name || user.email}</span>
        {user.name && <span className="block truncate text-caption text-rail-subtle">{user.email}</span>}
      </span>
      <button
        type="button"
        onClick={() => logout.mutate()}
        disabled={logout.isPending}
        aria-label="Sign out"
        title="Sign out"
        className="grid size-8 shrink-0 place-items-center rounded-sm text-rail-subtle transition-colors duration-150 hover:bg-rail-2 hover:text-rail-ink"
      >
        <LogOut size={16} aria-hidden />
      </button>
    </div>
  )
}

function LiveDot({ live, className = '', decorative = false }: { live: LiveState; className?: string; decorative?: boolean }) {
  return (
    <span
      className={`size-2 shrink-0 rounded-full ${live === 'live' ? 'bg-[#46c573]' : live === 'offline' ? 'bg-[#ff6f6b]' : 'bg-rail-subtle'} ${className}`}
      {...(decorative
        ? { 'aria-hidden': true }
        : { role: 'img', 'aria-label': `Live updates: ${LIVE_COPY[live].toLowerCase()}` })}
    />
  )
}

export function ScreenHeader({ title, children }: { title: string; children?: ReactNode }) {
  return (
    <header className="flex min-h-14 flex-wrap items-center justify-between gap-3 border-b border-hairline py-2.5 md:min-h-16 md:py-3">
      <h1 className="font-display text-[1.25rem] leading-tight font-extrabold tracking-[-0.015em] text-ink">{title}</h1>
      {children && <div className="flex flex-wrap items-center gap-2">{children}</div>}
    </header>
  )
}
