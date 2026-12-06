// Types mirror the backend's JSON (backend/src/learning_tracker/services.py).

export type MasteryLevel = 0 | 1 | 2 | 3

export interface TopicNode {
  id: number
  title: string
  est_hours: number
  mastery: MasteryLevel
  has_note: boolean
  subtopics: TopicNode[]
}

export interface ModuleNode {
  id: number
  title: string
  milestone: string
  coverage_pct: number
  topics: TopicNode[]
}

export interface GoalTree {
  id: number
  title: string
  status: 'draft' | 'active'
  version: number
  target_date: string | null
  coverage_pct: number
  hours_covered: number
  hours_total: number
  modules: ModuleNode[]
}

export interface GoalSnapshot {
  goal_id: number
  title: string
  status: 'draft' | 'active'
  coverage_pct: number
  hours_covered: number
  hours_total: number
  topics_by_mastery: Record<'not_started' | 'introduced' | 'practiced' | 'applied', number>
  modules: { title: string; coverage_pct: number }[]
  next_unstarted: string[]
  today: TodaySummary
}

export interface TodaySummary {
  day: string
  coverage_delta_pct: number
  logs: number
  hours_logged: number
}

export type EvidenceKind = 'read' | 'watch' | 'exercise' | 'code' | 'project' | 'teach'

export interface LogMatch {
  topic_id: number
  topic: string
  from: MasteryLevel
  to: MasteryLevel
  confidence: number
  evidence: string
  evidence_kind: EvidenceKind | ''
  learner_confirmed: boolean
}

export interface LogEntry {
  id: number
  goal_id: number
  day: string
  hours: number | null
  raw_text: string
  created_at: string
  status: 'waiting' | 'matched'
  coverage_before: number | null
  coverage_after: number | null
  matches: LogMatch[]
}

export interface ActionEntry {
  id: number
  tool: string
  summary: string
  payload: Record<string, unknown>
  created_at: string
}

const TOKEN_KEY = 'lt-token'

/** A token can arrive once as ?token=... (when the server runs with LT_API_TOKEN); it is then kept locally. */
export function apiToken(): string | null {
  const fromUrl = new URLSearchParams(window.location.search).get('token')
  if (fromUrl) {
    localStorage.setItem(TOKEN_KEY, fromUrl)
    const url = new URL(window.location.href)
    url.searchParams.delete('token')
    window.history.replaceState(null, '', url)
  }
  return localStorage.getItem(TOKEN_KEY)
}

export class ApiError extends Error {
  readonly status: number
  constructor(status: number, message: string) {
    super(message)
    this.status = status
  }
}

async function get<T>(path: string): Promise<T> {
  const token = apiToken()
  const res = await fetch(path, { headers: token ? { Authorization: `Bearer ${token}` } : {} })
  if (!res.ok) {
    const body = await res.json().catch(() => ({}))
    throw new ApiError(res.status, body.detail ?? res.statusText)
  }
  return res.json() as Promise<T>
}

export const api = {
  goals: () => get<GoalSnapshot[]>('/api/goals'),
  tree: (goalId: number) => get<GoalTree>(`/api/goals/${goalId}/tree`),
  logs: (goalId: number, limit = 60) => get<LogEntry[]>(`/api/goals/${goalId}/logs?limit=${limit}`),
  actions: (limit = 50) => get<ActionEntry[]>(`/api/actions?limit=${limit}`),
}

export function eventsUrl(): string {
  const token = apiToken()
  return token ? `/api/events?token=${encodeURIComponent(token)}` : '/api/events'
}
