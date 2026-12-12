import { Navigate, Route, Routes, useLocation } from 'react-router-dom'
import { lazy, Suspense } from 'react'
import { Layout } from './components/Layout'
import { ErrorState, SkeletonRows } from './components/States'
import { useSession } from './lib/session'
import { SignInScreen } from './screens/SignIn'
import { useLiveUpdates } from './lib/useLiveUpdates'
import { ChangesScreen } from './screens/Changes'
import { SettingsScreen } from './screens/Settings'
import { LogsScreen } from './screens/Logs'
import { RoadmapScreen } from './screens/Roadmap'
import { NowScreen } from './screens/Now'
import { ProgressScreen } from './screens/Progress'

// The Markdown, maths and diagram renderers load only when notes are opened.
const NotesScreen = lazy(() => import('./screens/Notes').then((m) => ({ default: m.NotesScreen })))
const NotesPrintScreen = lazy(() => import('./screens/NotesPrint').then((m) => ({ default: m.NotesPrintScreen })))

export default function App() {
  const session = useSession()
  if (session.isPending) return null
  if (session.isError)
    return (
      <main className="mx-auto max-w-[560px] px-5 pt-16">
        <ErrorState error={session.error} onRetry={() => void session.refetch()} />
      </main>
    )
  if (session.data.mode === 'accounts' && !session.data.user) return <SignInScreen session={session.data} />
  return <Dashboard />
}

function Dashboard() {
  const live = useLiveUpdates()
  // The print view is a bare page: no sidebar, light paper.
  if (useLocation().pathname === '/notes/print')
    return (
      <Suspense fallback={null}>
        <NotesPrintScreen />
      </Suspense>
    )
  return (
    <Layout live={live}>
      <Routes>
        <Route path="/" element={<NowScreen />} />
        <Route path="/today" element={<Navigate to="/" replace />} />
        <Route path="/roadmap" element={<RoadmapScreen />} />
        <Route path="/progress" element={<ProgressScreen />} />
        <Route path="/logs" element={<LogsScreen />} />
        <Route
          path="/notes"
          element={
            <Suspense fallback={<SkeletonRows />}>
              <NotesScreen />
            </Suspense>
          }
        />
        <Route path="/changes" element={<ChangesScreen />} />
        <Route path="/settings" element={<SettingsScreen />} />
        <Route path="*" element={<Navigate to="/" replace />} />
      </Routes>
    </Layout>
  )
}
