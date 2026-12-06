import { ScreenHeader } from '../components/Layout'
import { EmptyState } from '../components/States'

/** Screens whose data arrives with the Phase 1 tools. Each teaches the phrase that will fill it. */
const SCREENS = {
  today: {
    title: 'Today',
    empty: 'No plan for today',
    body: 'Your agent builds a time-boxed plan from your progress, weak spots and the hours you have.',
    phrase: 'Plan my day: 2 hours this evening, practice mode.',
  },
  progress: {
    title: 'Progress',
    empty: 'No history yet',
    body: 'Coverage over time, hours per day and your pace against the target date appear after your first logs.',
    phrase: 'How am I doing against my target date?',
  },
  logs: {
    title: 'Logs',
    empty: 'No logs yet',
    body: 'At the end of a session, tell your agent what you did. It matches your log to topics and updates coverage.',
    phrase: 'Log my day: read chapter 3 on networking and built a bridge network with two containers.',
  },
  notes: {
    title: 'Notes',
    empty: 'No notes yet',
    body: 'Send raw notes to your agent. It organises them into one Markdown sheet per topic, with examples and diagrams, saved in your notes git repo.',
    phrase: 'Organise these notes into my Docker networking sheet: <paste notes>',
  },
} as const

export function UpcomingScreen({ screen }: { screen: keyof typeof SCREENS }) {
  const s = SCREENS[screen]
  return (
    <>
      <ScreenHeader title={s.title} />
      <EmptyState
        title={s.empty}
        body={
          <>
            {s.body} <span className="text-ink-subtle">This screen fills in with the next release.</span>
          </>
        }
        phrase={s.phrase}
      />
    </>
  )
}
