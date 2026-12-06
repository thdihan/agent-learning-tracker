import { Navigate, Route, Routes } from 'react-router-dom'
import { Layout } from './components/Layout'
import { useLiveUpdates } from './lib/useLiveUpdates'
import { ChangesScreen } from './screens/Changes'
import { RoadmapScreen } from './screens/Roadmap'
import { UpcomingScreen } from './screens/Upcoming'

export default function App() {
  const live = useLiveUpdates()
  return (
    <Layout live={live}>
      <Routes>
        <Route path="/" element={<RoadmapScreen />} />
        <Route path="/today" element={<UpcomingScreen screen="today" />} />
        <Route path="/progress" element={<UpcomingScreen screen="progress" />} />
        <Route path="/logs" element={<UpcomingScreen screen="logs" />} />
        <Route path="/notes" element={<UpcomingScreen screen="notes" />} />
        <Route path="/changes" element={<ChangesScreen />} />
        <Route path="*" element={<Navigate to="/" replace />} />
      </Routes>
    </Layout>
  )
}
