import { Navigate, Route, Routes } from 'react-router-dom'
import { Layout } from './components/Layout'
import { useLiveUpdates } from './lib/useLiveUpdates'
import { ChangesScreen } from './screens/Changes'
import { LogsScreen } from './screens/Logs'
import { RoadmapScreen } from './screens/Roadmap'
import { TodayScreen } from './screens/Today'
import { UpcomingScreen } from './screens/Upcoming'

export default function App() {
  const live = useLiveUpdates()
  return (
    <Layout live={live}>
      <Routes>
        <Route path="/" element={<RoadmapScreen />} />
        <Route path="/today" element={<TodayScreen />} />
        <Route path="/progress" element={<UpcomingScreen screen="progress" />} />
        <Route path="/logs" element={<LogsScreen />} />
        <Route path="/notes" element={<UpcomingScreen screen="notes" />} />
        <Route path="/changes" element={<ChangesScreen />} />
        <Route path="*" element={<Navigate to="/" replace />} />
      </Routes>
    </Layout>
  )
}
