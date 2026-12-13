// Types mirror the backend's JSON (backend/src/learning_tracker/services.py).

export type MasteryLevel = 0 | 1 | 2 | 3

export interface TopicSource {
  resource_id: number
  section?: number
  note?: string
  title: string
  kind: ResourceKind
  location: string
  section_title: string | null
  ref: string | null
}

/** A node of the roadmap tree: a section (groups topics, no hours of its own) or an atomic topic. */
export interface TopicNode {
  id: number
  kind: 'section' | 'topic'
  title: string
  /** A topic's estimate; a section's is the sum of its topics. */
  est_hours: number
  /** Sections and subsections inside a section; empty for a topic. */
  children: TopicNode[]
  /** Topic fields (a section has none of these). */
  mastery: MasteryLevel
  has_note: boolean
  sources: TopicSource[]
  /** The open focus this topic waits in, if any. */
  focus?: { id: number; title: string; status: FocusStatus } | null
  /** How many times the topic has been finished in a focus. */
  rounds?: number
  /** When a started topic is next due for revision. */
  revision?: Pick<RevisionSchedule, 'due' | 'is_due' | 'overdue_days' | 'step' | 'steps' | 'last_revised'> | null
  /** Section fields. */
  topic_count?: number
  coverage_pct?: number
  /** What it is and why it matters. */
  description?: string
  /** Ideas, terms and techniques to understand. */
  concepts?: string[]
  /** What the learner can do when done. */
  outcomes?: string[]
  /** How to proceed, in light Markdown. */
  approach?: string
  /** The concepts and outcomes marked done, as the topic words them. */
  concepts_done?: string[]
  outcomes_done?: string[]
  /** How many concepts and outcomes the topic has, and how many are done. */
  items?: { concepts: number; concepts_done: number; outcomes: number; outcomes_done: number }
}

export type ItemKind = 'concept' | 'outcome'

export type ResourceKind = 'web' | 'pdf' | 'epub' | 'video' | 'text'

export interface ResourceSummary {
  id: number
  goal_id: number | null
  kind: ResourceKind
  title: string
  location: string
  status: string
  words: number
  sections: number
  created_at: string
}

export interface ModuleNode {
  id: number
  title: string
  milestone: string
  /** Optional: finish this module by (yyyy-mm-dd). */
  target_date?: string | null
  guide_md?: string
  coverage_pct: number
  topics: TopicNode[]
}

export interface GoalTree {
  id: number
  title: string
  status: 'draft' | 'active'
  paused?: boolean
  version: number
  target_date: string | null
  coverage_pct: number
  hours_covered: number
  hours_total: number
  modules: ModuleNode[]
  description?: string
  hours_per_week?: number | null
  /** Largest topic, in hours: one topic fits one day. */
  max_topic_hours?: number
  /** What a draft still lacks before it can be approved. */
  gaps?: string[]
}

// --- The learner's own roadmap edits (backend/src/learning_tracker/editing.py) ---

export interface GoalFields {
  title: string
  description: string
  target_date: string | null
  hours_per_week: number | null
}

export interface ModuleFields {
  title: string
  milestone: string
  guide_md: string
}

export interface TopicFields {
  title: string
  est_hours: number
  description: string
  concepts: string[]
  outcomes: string[]
  approach: string
}

/** A topic edit's result: what an agent would still be asked to add (advice for you). */
export interface TopicSaved {
  id: number
  kind: 'section' | 'topic'
  title: string
  warnings: string[]
}

export interface SectionFields {
  title: string
  description: string
}

// --- Focuses: short-term goals (backend/src/learning_tracker/focus.py) ---

export type FocusStatus = 'proposed' | 'active' | 'done' | 'closed'

export interface FocusPick {
  kind: 'module' | 'section' | 'topic'
  id: number
  title?: string
}

export interface FocusItem {
  id: number
  topic_id: number
  title: string
  module: string
  module_index: number
  /** Section titles above the topic, outermost first. */
  sections: string[]
  est_hours: number
  mastery: MasteryLevel
  target_level: MasteryLevel
  round: number
  done: boolean
  done_at: string | null
  done_level: MasteryLevel | null
  removed: boolean
  has_note: boolean
}

export interface Focus {
  id: number
  goal_id: number
  goal_title: string
  goal_paused: boolean
  title: string
  note: string
  target_date: string | null
  days_left: number | null
  status: FocusStatus
  created_by: 'you' | 'agent'
  created_at: string
  closed_at: string | null
  picks: FocusPick[]
  done: number
  total: number
  hours_done: number
  hours_total: number
  next: FocusItem | null
  items: FocusItem[]
}

export interface FocusFields {
  title: string
  note: string
  target_date: string | null
  status: 'active' | 'closed'
}

/** What the server found in a pasted or uploaded roadmap JSON. */
export interface RoadmapReport {
  ok: boolean
  errors: string[]
  gaps: string[]
  modules: number
  sections: number
  topics: number
  hours: number
}

export type Direction = 'up' | 'down'

// --- Today's plan by hand (backend/src/learning_tracker/planning.py) ---

/** A roadmap topic to add to today: unfinished, in roadmap order. */
export interface PlanCandidate {
  topic_id: number
  title: string
  path: string | null
  est_hours: number
  mastery: MasteryLevel
  mode: PlanMode
}

/** A plan after your edit, with what an agent's plan would be refused for (advice for you). */
export type EditedPlan = DailyPlan & { warnings: string[] }

export interface PlanFields {
  hours: number
  mode: PlanMode
  window: string
  summary: string
}

/** A block as you write it. Sources keep their resource link when they have one. */
export interface BlockFields {
  title: string
  minutes: number
  mode: PlanMode
  topic_id: number | null
  deliverable: string
  start: string
  reason: string
  steps: string[]
  sources: Pick<BlockSource, 'title' | 'url' | 'note' | 'resource_id' | 'section'>[]
}

export interface GoalDeletion {
  goal_id: number
  title: string
  deleted: { modules: number; topics: number; logs: number; plans: number; notes: number; proposals: number }
}

export interface GoalSnapshot {
  goal_id: number
  title: string
  status: 'draft' | 'active'
  paused?: boolean
  coverage_pct: number
  hours_covered: number
  hours_total: number
  topics_by_mastery: Record<'not_started' | 'introduced' | 'practiced' | 'applied', number>
  modules: { title: string; coverage_pct: number }[]
  next_unstarted: string[]
  today: TodaySummary
  open_proposals: number
}

export type ProposalKind = 'new' | 'deepen' | 'gap' | 'adjust' | 'replan'

export interface Proposal {
  id: number
  goal_id: number
  kind: ProposalKind
  title: string
  reason: string
  source: string
  status: 'proposed' | 'approved' | 'rejected'
  changes: string[]
  coverage_before: number | null
  coverage_after: number | null
  hours_total_before: number | null
  hours_total_after: number | null
  decision_note: string
  goal_version: number | null
  created_at: string
  resolved_at: string | null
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
  /** "you" when the learner set the level by hand. */
  set_by?: 'agent' | 'you'
}

/** A level the learner sets by hand: any level, up or down. */
export interface LevelFields {
  topic_id: number
  level: MasteryLevel
  evidence_kind: EvidenceKind | null
}

export interface LogFields {
  raw_text: string
  hours: number | null
  day: string | null
  levels: LevelFields[]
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

export type PlanMode = 'learn' | 'practice' | 'code' | 'project' | 'revise' | 'mixed'
export type BlockStatus = 'todo' | 'done' | 'skipped'

export interface PlanBlock {
  id: number
  title: string
  start: string
  minutes: number
  mode: PlanMode
  topic_id: number | null
  topic: string | null
  mastery: MasteryLevel | null
  deliverable: string
  reason: string
  /** Concrete learning steps, in order. */
  steps?: string[]
  /** What to use: a link, a book part, or an ingested resource's section. */
  sources?: BlockSource[]
  status: BlockStatus
  note: string
}

export interface BlockSource {
  title: string
  url?: string
  note?: string
  resource_id?: number
  section?: number
  section_title?: string | null
  ref?: string | null
}

export interface DayBudget {
  day: string
  hours_per_day: number
  planned_elsewhere: number
  hours_left: number
  other_plans: { goal_id: number; title: string; hours: number }[]
}

export interface LearnerProfile {
  name: string | null
  default_hours: number
  preferred_window: string | null
  preferred_modes: string[]
  level: string | null
  notes: string | null
  how_i_learn: string
  timezone: string
  updated_at?: string
}

export interface ReplanCut {
  id: number
  title: string
  module: string
  module_index: number
  est_hours: number
}

export interface ReplanOptions {
  goal_id: number
  title: string
  status: string
  behind: boolean
  target_date: string | null
  remaining_hours: number
  hours_per_week: number
  hours_per_week_from: string
  needed_hours_per_week: number | null
  projected_finish: string | null
  sentence: string
  offer: boolean
  move_date:
    | { possible: true; new_target: string; weeks_later: number; keep_date_hours_per_week: number | null }
    | { possible: false; reason: string }
    | null
  cut_topics: {
    possible: boolean
    fits: boolean
    topics: ReplanCut[]
    hours_saved: number
    hours_over: number
    coverage_before: number
    coverage_after: number
    hours_total_after: number
    protected: number
    reason?: string
  } | null
}

export interface ReplanFields {
  target_date?: string | null
  cut_topic_ids?: number[]
}

export type ProfileFields = Partial<Omit<LearnerProfile, 'name' | 'preferred_window' | 'level' | 'notes'>> & {
  name?: string
  preferred_window?: string
  level?: string
  notes?: string
}

export interface LlmStatus {
  configured: boolean
  model: string | null
}

export type PlanModeChoice = 'mixed' | 'learn' | 'practice' | 'code' | 'project' | 'revise'

export interface AiPlanRequest {
  hours: number
  window: string
  mode: PlanModeChoice
  focus: string
  replace: boolean
}

export interface AiPlanJob {
  goal_id: number
  status: 'running' | 'done' | 'failed'
  replace: boolean
  error: string
  started_at: string
  finished_at: string | null
}

export interface DailyPlan {
  id: number
  goal_id: number
  day: string
  hours: number
  mode: PlanMode
  window: string
  level: string
  summary: string
  updated_at: string
  minutes_planned: number
  minutes_done: number
  blocks: PlanBlock[]
}

export interface NoteSheetSummary {
  topic_id: number
  title: string
  subtopic: boolean
  words: number
  updated_at: string
}

export interface NoteModuleGroup {
  module_id: number
  module: string
  sheets: NoteSheetSummary[]
}

export interface NoteDetail {
  topic_id: number
  title: string
  goal_id: number
  module: string
  path: string
  dir: string
  markdown: string
  words: number
  updated_at: string
  history: { commit: string; message: string; time: number }[]
  /** What is still open for this topic on the roadmap (the sheet keeps no to-do list of its own). */
  mastery: MasteryLevel
  open_concepts: string[]
  open_outcomes: string[]
  concepts: string[]
  outcomes: string[]
}

export interface NoteHit {
  topic_id: number
  title: string
  module: string
  snippet: string
}

export interface PrintBundle {
  goal_id: number
  title: string
  description: string
  sheets: { topic_id: number; module: string; title: string; subtopic: boolean; dir: string; markdown: string }[]
}

export type PaceStatus = 'on_track' | 'behind' | 'past_due' | 'done' | 'no_target' | 'no_data'

export interface ProgressPoint {
  day: string
  coverage_pct: number
  hours_covered: number
  hours_logged: number
  logs: number
  planned_minutes: number
  done_minutes: number
}

export type Recall = 'good' | 'hard' | 'forgot'

export interface RevisionSchedule {
  topic_id: number
  level: MasteryLevel
  learned_on: string
  last_revised: string | null
  revisions: number
  step: number
  steps: number
  gap_days: number
  due: string
  is_due: boolean
  overdue_days: number
}

export interface RevisionRow extends RevisionSchedule {
  title: string
  path: string
  goal_id: number
  goal_title: string
  module_index: number
  has_quiz?: boolean
}

export interface TimelineModule {
  id: number
  index: number
  title: string
  target_date: string | null
  days_left: number | null
  coverage_pct: number
  hours_total: number
  hours_left: number
  done: boolean
  needed_hours_per_week: number | null
  warnings: string[]
}

export interface Timeline {
  goal_id: number
  title: string
  today: string
  start_day: string
  target_date: string | null
  hours_per_week: number | null
  warnings: string[]
  modules: TimelineModule[]
  focuses: { id: number; title: string; target_date: string | null }[]
  needs_a_date: { kind: 'goal' | 'module' | 'focus'; id: number; title: string }[]
}

export interface DatesFields {
  goal?: string | null
  modules?: { module_id: number; date: string | null }[]
  focuses?: { focus_id: number; date: string | null }[]
}

export interface CalendarKeyInfo {
  exists: boolean
  hint: string | null
  created_at: string | null
  /** Only when the key was just made: the private link's path. */
  path?: string
}

export type QuizGrade = 'right' | 'partly' | 'wrong'

export interface QuizQuestion {
  id: string
  kind: 'choice' | 'short'
  prompt: string
  choices: string[]
  /** Left out when the quiz is fetched for taking. */
  answer?: string
  explanation?: string
  concept: string
  outcome: string
}

export interface QuizAttempt {
  id: number
  quiz_id: number
  day: string
  score_pct: number
  results: { question_id: string; answer: string; grade: QuizGrade }[]
  set_by: 'you' | 'agent'
}

export interface Quiz {
  id: number
  topic_id: number
  topic: string
  title: string
  created_by: 'agent' | 'you' | 'ai'
  updated_at: string
  questions: QuizQuestion[]
  attempts: QuizAttempt[]
  best_pct: number | null
  last_pct: number | null
  warnings?: string[]
}

export interface QuizSummary {
  id: number
  topic_id: number
  path: string
  title: string
  questions: number
  created_by: 'agent' | 'you' | 'ai'
  attempts: number
  last_pct: number | null
  last_day: string | null
  best_pct: number | null
}

export interface QuestionFields {
  kind: 'choice' | 'short'
  prompt: string
  choices: string[]
  answer: string
  explanation: string
  concept: string
  outcome: string
}

export interface QuizFields {
  title: string
  questions: QuestionFields[]
}

export interface QuizAnswer {
  question_id: string
  answer: string
  grade?: QuizGrade
}

export interface QuizResult {
  attempt_id: number
  quiz_id: number
  topic_id: number
  score_pct: number
  summary: string
  results: { question_id: string; answer: string; grade: QuizGrade; correct: string; explanation: string }[]
  effects: string[]
  marked: { kind: 'concept' | 'outcome'; item: string }[]
  level: MasteryLevel
  can_count_as_practice: boolean
}

export interface RevisionQueue {
  today: string
  ladder_days: number[]
  due: RevisionRow[]
  upcoming: RevisionRow[]
}

export interface ReviewMoved {
  topic_id: number
  title: string
  path: string
  module_index: number
  from_level: MasteryLevel | null
  to_level: MasteryLevel | null
  evidence: string[]
  log_ids: number[]
  focus: string | null
  concepts_done: string[]
  outcomes_done: string[]
}

export interface ReviewNextAction {
  text: string
  topic_id: number | null
}

export interface ReviewFigures {
  coverage_start_pct: number
  coverage_end_pct: number
  coverage_gain_pct: number
  hours_covered_gain: number
  hours_logged: number
  logs: number
  active_days: number
  planned_minutes: number
  done_minutes: number
  topics_moved: number
  items_done: number
  stuck_topic_ids: number[]
  revisions?: number
  quizzes?: number
  quiz_avg_pct?: number | null
  pace_status: string
}

export interface WeeklyReview {
  goal_id: number
  goal_title: string
  week_start: string
  week_end: string
  current_week: boolean
  is_due: boolean
  figures: ReviewFigures
  moved: ReviewMoved[]
  stuck: {
    topics: { topic_id: number; title: string; path: string; module_index: number; level: MasteryLevel; days: number; still_stuck: boolean }[]
    skipped_blocks: { day: string; block_id: number; title: string; minutes: number; note: string }[]
    unmatched_logs: { log_id: number; day: string; text: string }[]
    quiet_focuses: { focus_id: number; title: string; open: number }[]
    overdue_revisions?: { topic_id: number; title: string; path: string; module_index: number; level: MasteryLevel; overdue_days: number }[]
  }
  decisions: {
    proposals: { id: number; title: string; type: string }[]
    pace: { status: string; target_date: string | null; projected_finish: string | null; needed_hours_per_week: number | null }
    behind: boolean
  }
  saved: {
    summary: string
    next_actions: ReviewNextAction[]
    reflection: string
    created_by: 'agent' | 'you'
    updated_at: string
  } | null
  first_snapshot: boolean
  previous: { week_start: string; figures: ReviewFigures } | null
  comparison: Partial<Record<'coverage_gain_pct' | 'hours_covered_gain' | 'hours_logged' | 'active_days' | 'topics_moved' | 'items_done' | 'revisions' | 'quizzes', number>> | null
  warnings?: string[]
}

export interface ReviewFields {
  summary: string
  next_actions: ReviewNextAction[]
  reflection: string
}

export interface ProgressReport {
  goal_id: number
  title: string
  today: string
  start_day: string
  coverage_pct: number
  hours_covered: number
  hours_total: number
  series: ProgressPoint[]
  week: { coverage_delta_pct: number; hours_logged: number; topics_moved: number }
  pace: {
    status: PaceStatus
    window_days: number
    covered_hours_per_week: number
    logged_hours_per_week: number
    planned_hours_per_week: number | null
    remaining_hours: number
    target_date: string | null
    days_left: number | null
    needed_hours_per_week: number | null
    projected_finish: string | null
  }
  streak: { current_days: number; longest_days: number; active_days_28: number }
  modules: { id: number; title: string; coverage_pct: number; hours_by_level: [number, number, number, number] }[]
}

export type Actor = 'agent' | 'you' | 'ai'

export interface UndoPreview {
  action: { id: number; tool: string; summary: string; actor: Actor; at: string } | null
  undoable: boolean
  reason?: string
}

export interface ActionEntry {
  id: number
  tool: string
  summary: string
  actor: Actor
  payload: Record<string, unknown>
  created_at: string
  undone_at: string | null
  undoable: boolean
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
  readonly code: string
  constructor(status: number, message: string, code = '') {
    super(message)
    this.status = status
    this.code = code
  }
}

/** Fired when the server says the session has ended (signed out elsewhere, expired, password changed). */
export const SIGNED_OUT_EVENT = 'lt-signed-out'

async function failure(res: Response): Promise<ApiError> {
  const body = await res.json().catch(() => ({}))
  const error = new ApiError(res.status, body.detail ?? res.statusText, body.code ?? '')
  if (error.code === 'auth_required') window.dispatchEvent(new Event(SIGNED_OUT_EVENT))
  return error
}

async function request<T>(path: string, init: RequestInit = {}): Promise<T> {
  const token = apiToken()
  const headers: Record<string, string> = token ? { Authorization: `Bearer ${token}` } : {}
  if (init.body) headers['Content-Type'] = 'application/json'
  const res = await fetch(path, { ...init, headers })
  if (!res.ok) throw await failure(res)
  return res.json() as Promise<T>
}

const get = <T,>(path: string) => request<T>(path)

/** Send a file as the raw request body (the server checks its type and size). */
async function uploadFile<T>(path: string, file: File): Promise<T> {
  const token = apiToken()
  const res = await fetch(path, {
    method: 'POST',
    body: file,
    headers: { 'Content-Type': 'application/octet-stream', ...(token ? { Authorization: `Bearer ${token}` } : {}) },
  })
  if (!res.ok) throw await failure(res)
  return res.json() as Promise<T>
}
const send = <T,>(method: 'POST' | 'PUT' | 'PATCH' | 'DELETE', path: string, body?: unknown) =>
  request<T>(path, { method, ...(body === undefined ? {} : { body: JSON.stringify(body) }) })

export const api = {
  goals: () => get<GoalSnapshot[]>('/api/goals'),
  day: () => get<DayBudget>('/api/day'),
  pauseGoal: (goalId: number, paused: boolean) => send<unknown>('POST', `/api/goals/${goalId}/pause`, { paused }),
  tree: (goalId: number) => get<GoalTree>(`/api/goals/${goalId}/tree`),
  logs: (goalId: number, limit = 60) => get<LogEntry[]>(`/api/goals/${goalId}/logs?limit=${limit}`),
  plan: (goalId: number) => get<DailyPlan | null>(`/api/goals/${goalId}/plan`),
  profile: () => get<LearnerProfile>('/api/profile'),
  updateProfile: (body: ProfileFields) => send<LearnerProfile>('PATCH', '/api/profile', body),
  llmStatus: () => get<LlmStatus>('/api/llm'),
  planWithAI: (goalId: number, body: AiPlanRequest) =>
    request<AiPlanJob>(`/api/goals/${goalId}/plan/ai`, { method: 'POST', body: JSON.stringify(body) }),
  aiPlanJob: (goalId: number) => get<AiPlanJob | null>(`/api/goals/${goalId}/plan/ai`),
  setBlockStatus: (blockId: number, status: BlockStatus, recall?: Recall) =>
    request<{ id: number; status: BlockStatus }>(`/api/plan-blocks/${blockId}`, {
      method: 'POST',
      body: JSON.stringify(recall ? { status, recall } : { status }),
    }),
  revisions: (goalId?: number) => get<RevisionQueue>(`/api/revisions${goalId ? `?goal_id=${goalId}` : ''}`),
  recordRevision: (topicId: number, recall: Recall) =>
    send<{ revision_id: number; schedule: RevisionSchedule }>('POST', `/api/topics/${topicId}/revisions`, { recall }),
  timeline: (goalId: number) => get<Timeline>(`/api/goals/${goalId}/timeline`),
  setDates: (goalId: number, body: DatesFields) => send<Timeline>('PUT', `/api/goals/${goalId}/dates`, body),
  replanOptions: (goalId: number) => get<ReplanOptions>(`/api/goals/${goalId}/replan`),
  replan: (goalId: number, body: ReplanFields) =>
    send<{ goal_id: number; changes: string[]; warnings: string[] }>('POST', `/api/goals/${goalId}/replan`, body),
  calendarKey: () => get<CalendarKeyInfo>('/api/calendar'),
  newCalendarKey: () => send<CalendarKeyInfo>('POST', '/api/calendar/key'),
  revokeCalendarKey: () => send<{ revoked: boolean }>('DELETE', '/api/calendar/key'),
  quizzes: (topicId: number) => get<QuizSummary[]>(`/api/quizzes?topic_id=${topicId}`),
  quiz: (quizId: number, withKey = false) => get<Quiz>(`/api/quizzes/${quizId}${withKey ? '?with_key=true' : ''}`),
  createQuiz: (topicId: number, body: QuizFields) => send<Quiz>('POST', `/api/topics/${topicId}/quizzes`, body),
  editQuiz: (quizId: number, body: QuizFields) => send<Quiz>('PUT', `/api/quizzes/${quizId}`, body),
  removeQuiz: (quizId: number) => send<{ removed: number }>('DELETE', `/api/quizzes/${quizId}`),
  takeQuiz: (quizId: number, answers: QuizAnswer[], countAsPractice: boolean) =>
    send<QuizResult>('POST', `/api/quizzes/${quizId}/attempts`, { answers, count_as_practice: countAsPractice }),
  generateQuiz: (topicId: number) => send<Quiz>('POST', `/api/topics/${topicId}/quizzes/ai`),
  resources: (goalId: number) => get<ResourceSummary[]>(`/api/goals/${goalId}/resources`),
  notes: (goalId: number) => get<NoteModuleGroup[]>(`/api/goals/${goalId}/notes`),
  note: (topicId: number) => get<NoteDetail>(`/api/notes/${topicId}`),
  searchNotes: (q: string, goalId: number) =>
    get<NoteHit[]>(`/api/notes/search?q=${encodeURIComponent(q)}&goal_id=${goalId}`),
  notesPrint: (goalId: number) => get<PrintBundle>(`/api/goals/${goalId}/notes/print`),
  proposals: (status?: Proposal['status']) => get<Proposal[]>(`/api/proposals${status ? `?status=${status}` : ''}`),
  resolveProposal: (id: number, approve: boolean, note = '') =>
    request<Proposal>(`/api/proposals/${id}/resolve`, { method: 'POST', body: JSON.stringify({ approve, note }) }),
  deleteGoal: (goalId: number, confirmTitle: string) =>
    request<GoalDeletion>(`/api/goals/${goalId}/delete`, {
      method: 'POST',
      body: JSON.stringify({ confirm_title: confirmTitle }),
    }),
  progress: (goalId: number, days: number) => get<ProgressReport>(`/api/goals/${goalId}/progress?days=${days}`),
  review: (goalId: number, week?: string) =>
    get<WeeklyReview>(`/api/goals/${goalId}/review${week ? `?week=${week}` : ''}`),
  saveReview: (goalId: number, week: string, body: ReviewFields) =>
    send<WeeklyReview>('PUT', `/api/goals/${goalId}/review/${week}`, body),
  actions: (limit = 50) => get<ActionEntry[]>(`/api/actions?limit=${limit}`),
  undoPreview: () => get<UndoPreview>('/api/actions/undo'),
  undo: (actionId: number) => send<unknown>('POST', '/api/actions/undo', { action_id: actionId }),

  createGoal: (body: GoalFields) => send<{ id: number; title: string }>('POST', '/api/goals', body),
  updateGoal: (goalId: number, body: Partial<GoalFields>) => send<{ id: number }>('PATCH', `/api/goals/${goalId}`, body),
  approveGoal: (goalId: number) =>
    send<{ id: number; status: 'active'; warnings: string[] }>('POST', `/api/goals/${goalId}/approve`),
  addModule: (goalId: number, body: ModuleFields) => send<{ id: number }>('POST', `/api/goals/${goalId}/modules`, body),
  updateModule: (moduleId: number, body: Partial<ModuleFields>) =>
    send<{ id: number }>('PATCH', `/api/modules/${moduleId}`, body),
  moveModule: (moduleId: number, direction: Direction) =>
    send<{ id: number }>('POST', `/api/modules/${moduleId}/move`, { direction }),
  removeModule: (moduleId: number) => send<{ id: number }>('POST', `/api/modules/${moduleId}/remove`),
  addTopic: (moduleId: number, topic: TopicFields, parentTopicId?: number) =>
    send<TopicSaved>('POST', `/api/modules/${moduleId}/topics`, { topic, parent_topic_id: parentTopicId ?? null }),
  updateTopic: (topicId: number, body: Partial<TopicFields>) => send<TopicSaved>('PATCH', `/api/topics/${topicId}`, body),
  moveTopic: (topicId: number, direction: Direction) =>
    send<{ id: number }>('POST', `/api/topics/${topicId}/move`, { direction }),
  removeTopic: (topicId: number) => send<{ id: number }>('POST', `/api/topics/${topicId}/remove`),
  splitTopic: (topicId: number, parts: TopicFields[]) =>
    send<TopicSaved>('POST', `/api/topics/${topicId}/split`, { parts }),
  addSection: (moduleId: number, section: SectionFields, parentSectionId?: number) =>
    send<TopicSaved>('POST', `/api/modules/${moduleId}/sections`, {
      section,
      parent_section_id: parentSectionId ?? null,
    }),
  checkRoadmap: (doc: unknown) => send<RoadmapReport>('POST', '/api/roadmaps/check', doc),
  importRoadmap: (doc: unknown) => send<RoadmapReport & { id: number }>('POST', '/api/roadmaps/import', doc),

  focuses: (goalId?: number, includeClosed = false) =>
    get<Focus[]>(
      `/api/focuses?include_closed=${includeClosed}${goalId != null ? `&goal_id=${goalId}` : ''}`,
    ),
  createFocus: (goalId: number, picks: FocusPick[], title = '') =>
    send<{ focus: Focus; skipped: string[] }>('POST', '/api/focuses', {
      goal_id: goalId,
      picks: picks.map(({ kind, id }) => ({ kind, id })),
      title,
    }),
  addToFocus: (focusId: number, picks: FocusPick[]) =>
    send<{ focus: Focus; added: number; skipped: string[] }>('POST', `/api/focuses/${focusId}/picks`, {
      picks: picks.map(({ kind, id }) => ({ kind, id })),
    }),
  updateFocus: (focusId: number, body: Partial<FocusFields>) => send<Focus>('PATCH', `/api/focuses/${focusId}`, body),
  finishItem: (itemId: number, level?: MasteryLevel) =>
    send<Focus>('POST', `/api/focus-items/${itemId}/done`, level ? { level } : {}),
  reopenItem: (itemId: number) => send<Focus>('POST', `/api/focus-items/${itemId}/reopen`),
  removeFocusItem: (itemId: number) => send<Focus>('POST', `/api/focus-items/${itemId}/remove`),

  planCandidates: (goalId: number) => get<PlanCandidate[]>(`/api/goals/${goalId}/plan/candidates`),
  planWarnings: (goalId: number) => get<string[]>(`/api/goals/${goalId}/plan/warnings`),
  startPlan: (goalId: number, hours?: number) => send<EditedPlan>('POST', `/api/goals/${goalId}/plan/start`, { hours }),
  addTopicToday: (goalId: number, topicId: number) =>
    send<EditedPlan>('POST', `/api/goals/${goalId}/plan/topics`, { topic_id: topicId }),
  updatePlan: (planId: number, body: Partial<PlanFields>) => send<EditedPlan>('PATCH', `/api/plans/${planId}`, body),
  addBlock: (planId: number, body: BlockFields) => send<EditedPlan>('POST', `/api/plans/${planId}/blocks`, body),
  updateBlock: (blockId: number, body: Partial<BlockFields>) =>
    send<EditedPlan>('PATCH', `/api/plan-blocks/${blockId}`, body),
  moveBlock: (blockId: number, direction: Direction) =>
    send<EditedPlan>('POST', `/api/plan-blocks/${blockId}/move`, { direction }),
  removeBlock: (blockId: number) => send<EditedPlan>('POST', `/api/plan-blocks/${blockId}/remove`),

  markTopicItem: (topicId: number, kind: ItemKind, item: string, done: boolean) =>
    send<{ topic_id: number }>('POST', `/api/topics/${topicId}/items`, { kind, item, done }),
  logByHand: (goalId: number, body: LogFields) => send<{ log_id: number }>('POST', `/api/goals/${goalId}/logs`, body),
  setLevels: (logId: number, levels: LevelFields[]) => send<{ log_id: number }>('POST', `/api/logs/${logId}/levels`, levels),

  library: () => get<ResourceSummary[]>('/api/resources'),
  addLink: (url: string, goalId: number | null, title = '') =>
    send<ResourceSummary>('POST', '/api/resources/link', { url, goal_id: goalId, title }),
  addText: (title: string, text: string, goalId: number | null) =>
    send<ResourceSummary>('POST', '/api/resources/text', { title, text, goal_id: goalId }),
  uploadResource: (file: File, goalId: number | null) =>
    uploadFile<ResourceSummary>(
      `/api/resources/upload?name=${encodeURIComponent(file.name)}${goalId != null ? `&goal_id=${goalId}` : ''}`,
      file,
    ),
  setResourceGoal: (resourceId: number, goalId: number | null) =>
    send<ResourceSummary>('POST', `/api/resources/${resourceId}/goal`, { goal_id: goalId }),
  writeNote: (topicId: number, markdown: string) =>
    send<{ path: string; words: number }>('PUT', `/api/notes/${topicId}`, { markdown }),
  saveDiagram: (topicId: number, name: string, svg: string) =>
    send<{ path: string; markdown: string }>('POST', `/api/notes/${topicId}/assets`, { name, svg }),
}

// --- accounts ---------------------------------------------------------------------------------

export interface AuthUser {
  id: number
  email: string
  name: string
  is_owner: boolean
  created_at: string
}

/** Who is signed in. mode "off": this tracker runs without accounts (one shared tracker). */
export interface AuthSession {
  mode: 'accounts' | 'off'
  user: AuthUser | null
  registration_open: boolean
  has_accounts?: boolean
  email_enabled: boolean
}

export interface AgentToken {
  id: number
  name: string
  hint: string
  created_at: string
  last_used_at: string | null
  /** Only in the answer that created it. */
  token?: string
}

export const authApi = {
  session: () => get<AuthSession>('/api/auth/session'),
  register: (body: { email: string; password: string; name: string }) =>
    send<AuthSession>('POST', '/api/auth/register', body),
  login: (body: { email: string; password: string }) => send<AuthSession>('POST', '/api/auth/login', body),
  logout: () => send<AuthSession>('POST', '/api/auth/logout'),
  forgot: (email: string) =>
    send<{ sent: boolean; email_enabled: boolean; minutes: number }>('POST', '/api/auth/forgot', { email }),
  reset: (body: { email: string; code: string; password: string }) =>
    send<AuthSession>('POST', '/api/auth/reset', body),
  changePassword: (body: { current_password: string; new_password: string }) =>
    send<AuthSession>('POST', '/api/auth/password', body),
  rename: (name: string) => send<AuthSession>('PATCH', '/api/auth/me', { name }),
  tokens: () => get<AgentToken[]>('/api/auth/tokens'),
  createToken: (name: string) => send<AgentToken>('POST', '/api/auth/tokens', { name }),
  revokeToken: (id: number) => send<{ revoked: number }>('DELETE', `/api/auth/tokens/${id}`),
}

export function eventsUrl(): string {
  const token = apiToken()
  return token ? `/api/events?token=${encodeURIComponent(token)}` : '/api/events'
}

/** A URL the browser fetches by itself (<img>, downloads), carrying the token as a query parameter. */
export function authedUrl(path: string): string {
  const token = apiToken()
  if (!token) return path
  return `${path}${path.includes('?') ? '&' : '?'}token=${encodeURIComponent(token)}`
}

/** A diagram referenced from a sheet ("assets/x.svg"), resolved against the sheet's folder. */
export function noteAssetUrl(dir: string, src: string): string | null {
  if (!/^assets\/[\w.-]+\.svg$/.test(src)) return null
  return authedUrl(`/api/notes/assets/${dir}/${src}`)
}
