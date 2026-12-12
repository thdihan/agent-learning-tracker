import { createContext, useContext } from 'react'
import type { TopicFields, TopicNode } from './api'

/** Whether the Roadmap shows its edit controls, and the largest topic a day can hold. */
export const RoadmapEditContext = createContext<{
  editing: boolean
  maxHours: number
  goalId: number
  /** Topic ids in today's plan; null while the goal is a draft (drafts have no plans). */
  inToday: Set<number> | null
  /** Each topic's sources show only when the learner asks (the Sources button). */
  showSources: boolean
  /** Parts of the roadmap can go into a focus (an active roadmap that is not paused). */
  focusable: boolean
  /** The roadmap is active, so its concepts and outcomes can be ticked off. */
  trackable: boolean
}>({
  editing: false,
  maxHours: 2,
  goalId: 0,
  inToday: null,
  showSources: false,
  focusable: false,
  trackable: false,
})

export const useRoadmapEdit = () => useContext(RoadmapEditContext)

export const emptyTopic = (): TopicFields => ({
  title: '',
  est_hours: 1,
  description: '',
  concepts: [],
  outcomes: [],
  approach: '',
})

export const topicFields = (t: TopicNode): TopicFields => ({
  title: t.title,
  est_hours: t.est_hours,
  description: t.description ?? '',
  concepts: t.concepts ?? [],
  outcomes: t.outcomes ?? [],
  approach: t.approach ?? '',
})

/** Round to the nearest quarter hour, at least 15 minutes. */
const quarter = (h: number) => Math.max(0.25, Math.round(h * 4) / 4)

/** Deal items out over n parts, keeping their order: [a,b,c,d,e] / 2 → [a,b,c], [d,e]. */
function deal<T>(items: T[], n: number): T[][] {
  const out: T[][] = Array.from({ length: n }, () => [])
  const size = Math.ceil(items.length / n)
  items.forEach((x, i) => out[Math.min(n - 1, Math.floor(i / Math.max(1, size)))].push(x))
  return out
}

/**
 * A first cut of a split: enough parts that each fits a day, the hours shared out evenly, and
 * the concepts and outcomes dealt out in order. A part is named after its first concept when
 * there is one. The learner edits it before saving.
 */
export function proposeSplit(topic: TopicNode, maxHours: number): TopicFields[] {
  const n = Math.max(2, Math.ceil(topic.est_hours / maxHours))
  const concepts = deal(topic.concepts ?? [], n)
  const outcomes = deal(topic.outcomes ?? [], n)
  const each = Math.min(maxHours, quarter(topic.est_hours / n))
  return Array.from({ length: n }, (_, i) => ({
    title: concepts[i][0] ? `${topic.title}: ${concepts[i][0]}` : `${topic.title}, part ${i + 1}`,
    est_hours: each,
    description: '',
    concepts: concepts[i],
    outcomes: outcomes[i],
    approach: '',
  }))
}
