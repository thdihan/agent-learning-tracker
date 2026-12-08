import { Navigate, Route, Routes, useLocation } from 'react-router-dom'
import { lazy, Suspense } from 'react'
import { Layout } from './components/Layout'
import { SkeletonRows } from './components/States'
import { useLiveUpdates } from './lib/useLiveUpdates'
import { ChangesScreen } from './screens/Changes'
import { SettingsScreen } from './screens/Settings'
import { LogsScreen } from './screens/Logs'
import { RoadmapScreen } from './screens/Roadmap'
import { TodayScreen } from './screens/Today'
import { ProgressScreen } from './screens/Progress'

// The Markdown, maths and diagram renderers load only when notes are opened.
const NotesScreen = lazy(() => import('./screens/Notes').then((m) => ({ default: m.NotesScreen })))
const NotesPrintScreen = lazy(() => import('./screens/NotesPrint').then((m) => ({ default: m.NotesPrintScreen })))

export default function App() {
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
        <Route path="/" element={<TodayScreen />} />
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
