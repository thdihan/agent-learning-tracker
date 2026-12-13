import { useQuery } from '@tanstack/react-query'
import { Check, Pencil, Plus, Sparkles, Trash2, X } from 'lucide-react'
import { useId, useState } from 'react'
import {
  api,
  type MasteryLevel,
  type QuestionFields,
  type Quiz,
  type QuizAnswer,
  type QuizFields,
  type QuizGrade,
  type QuizResult,
  type QuizSummary,
} from '../lib/api'
import { useWrite } from '../lib/useWrite'
import { Button, FormError, IconButton, ListEditor, Select, TextArea, TextInput, Warnings } from './Form'
import { RichText } from './RichText'
import { AgentPhrase } from './States'

const AUTHOR: Record<QuizSummary['created_by'], string> = { agent: 'by your agent', you: 'by you', ai: 'by AI' }
const GRADE_WORD: Record<QuizGrade, string> = { right: 'Right', partly: 'Partly', wrong: 'Wrong' }
const POINTS: Record<QuizGrade, number> = { right: 1, partly: 0.5, wrong: 0 }
const PASS = 80

const norm = (s: string) => s.trim().replace(/\s+/g, ' ').toLowerCase()

/**
 * Quizzes on one topic, below its note sheet: take one, write or edit one by hand, or have the
 * model API write one from the sheet. A result counts as a revision and ticks what was answered right.
 */
export function QuizPanel({
  topicId,
  title,
  mastery,
  concepts,
  outcomes,
  startFirst,
}: {
  topicId: number
  title: string
  mastery: MasteryLevel
  concepts: string[]
  outcomes: string[]
  /** Open the newest quiz for taking (from a "Quiz" link on Now). */
  startFirst?: boolean
}) {
  const quizzes = useQuery({ queryKey: ['quizzes', topicId], queryFn: () => api.quizzes(topicId) })
  const llm = useQuery({ queryKey: ['llm'], queryFn: api.llmStatus, staleTime: 60_000 })
  const [mode, setMode] = useState<{ kind: 'take' | 'edit'; id: number } | { kind: 'new' } | null>(null)
  const generate = useWrite(() => api.generateQuiz(topicId))
  const list = quizzes.data ?? []
  const newest = list.length ? list[list.length - 1] : null
  const [autoStart, setAutoStart] = useState(!!startFirst)
  const active = mode ?? (autoStart && newest ? { kind: 'take' as const, id: newest.id } : null)
  const close = () => {
    setMode(null)
    setAutoStart(false)
  }

  return (
    <section aria-labelledby="quizzes-heading" id="quizzes" className="mt-10 max-w-[68ch] border-t border-hairline pt-6">
      <div className="flex flex-wrap items-baseline justify-between gap-2">
        <h3 id="quizzes-heading" className="text-heading text-ink">
          Quizzes
        </h3>
        {!active && (
          <div className="flex flex-wrap gap-2">
            {llm.data?.configured && (
              <Button onClick={() => generate.mutate(undefined)} disabled={generate.isPending}>
                <Sparkles size={14} aria-hidden /> {generate.isPending ? 'Writing from your notes…' : 'Generate with AI'}
              </Button>
            )}
            <Button onClick={() => setMode({ kind: 'new' })}>
              <Plus size={14} aria-hidden /> Write a quiz
            </Button>
          </div>
        )}
      </div>
      <p className="mt-1 text-body-sm text-ink-subtle">
        Test what stayed. A result counts as a revision of {title}, and at 50% or more it ticks the concepts and outcomes you got right.
      </p>
      <FormError error={generate.error} />

      {active?.kind === 'take' ? (
        <QuizTaker key={active.id} quizId={active.id} mastery={mastery} onClose={close} />
      ) : active?.kind === 'edit' ? (
        <QuizEditorLoader quizId={active.id} topicId={topicId} concepts={concepts} outcomes={outcomes} onDone={close} />
      ) : active?.kind === 'new' ? (
        <QuizEditor topicId={topicId} concepts={concepts} outcomes={outcomes} onDone={close} />
      ) : list.length === 0 ? (
        quizzes.isPending ? null : (
          <div className="mt-3">
            <p className="text-body-sm text-ink-muted">No quizzes on this topic yet.</p>
            <AgentPhrase phrase={`Quiz me on ${title}`} />
          </div>
        )
      ) : (
        <ul className="mt-3 divide-y divide-hairline border-y border-hairline">
          {list.map((q) => (
            <QuizRow key={q.id} quiz={q} onTake={() => setMode({ kind: 'take', id: q.id })} onEdit={() => setMode({ kind: 'edit', id: q.id })} />
          ))}
        </ul>
      )}
    </section>
  )
}

function QuizRow({ quiz: q, onTake, onEdit }: { quiz: QuizSummary; onTake: () => void; onEdit: () => void }) {
  const remove = useWrite(() => api.removeQuiz(q.id))
  return (
    <li className="flex flex-col gap-2 py-3 sm:flex-row sm:items-center sm:justify-between">
      <div className="min-w-0">
        <p className="text-body text-ink">{q.title}</p>
        <p className="mt-0.5 text-caption text-ink-subtle tabular">
          {q.questions} {q.questions === 1 ? 'question' : 'questions'} · {AUTHOR[q.created_by]}
          {q.attempts > 0
            ? ` · last ${q.last_pct}% (${relativeDay(q.last_day!)}) · best ${q.best_pct}%`
            : ' · not taken yet'}
        </p>
        <FormError error={remove.error} />
      </div>
      <div className="flex items-center gap-1">
        <Button variant="primary" onClick={onTake}>
          Take quiz
        </Button>
        <IconButton label={`Edit ${q.title}`} onClick={onEdit}>
          <Pencil size={15} aria-hidden />
        </IconButton>
        <IconButton label={`Remove ${q.title}`} onClick={() => remove.mutate(undefined)} disabled={remove.isPending}>
          <Trash2 size={15} aria-hidden />
        </IconButton>
      </div>
    </li>
  )
}

function relativeDay(iso: string): string {
  const today = new Date()
  const d = new Date(`${iso}T00:00:00`)
  const days = Math.round((new Date(today.getFullYear(), today.getMonth(), today.getDate()).getTime() - d.getTime()) / 86_400_000)
  if (days <= 0) return 'today'
  return days === 1 ? 'yesterday' : `${days} days ago`
}

// --- Taking a quiz --------------------------------------------------------------------------

function QuizTaker({ quizId, mastery, onClose }: { quizId: number; mastery: MasteryLevel; onClose: () => void }) {
  const quiz = useQuery({ queryKey: ['quiz', quizId], queryFn: () => api.quiz(quizId) })
  const [answers, setAnswers] = useState<Record<string, string>>({})
  const [checked, setChecked] = useState<Quiz | null>(null)
  const [grades, setGrades] = useState<Record<string, QuizGrade>>({})
  const [practice, setPractice] = useState(false)
  const [result, setResult] = useState<QuizResult | null>(null)
  const check = useWrite(() => api.quiz(quizId, true), setChecked)
  const save = useWrite(
    (body: { answers: QuizAnswer[]; practice: boolean }) => api.takeQuiz(quizId, body.answers, body.practice),
    setResult,
  )
  if (!quiz.data) return quiz.isError ? <FormError error={quiz.error} /> : null
  const q = quiz.data
  if (result) return <QuizOutcome quiz={q} result={result} onClose={onClose} />

  const graded = checked
    ? checked.questions.map((x) => {
        const given = answers[x.id]?.trim() ?? ''
        if (x.kind === 'choice') return given && norm(given) === norm(x.answer ?? '') ? 'right' : 'wrong'
        return given ? grades[x.id] : 'wrong'
      })
    : []
  const ungraded = graded.some((g) => g === undefined)
  const pct = checked && !ungraded ? Math.round((100 * graded.reduce((n, g) => n + POINTS[g as QuizGrade], 0)) / graded.length) : null
  const canPractice = mastery === 1 && pct != null && pct >= PASS
  const unanswered = q.questions.filter((x) => !answers[x.id]?.trim()).length

  return (
    <form
      className="mt-4"
      aria-label={`Taking ${q.title}`}
      onSubmit={(e) => {
        e.preventDefault()
        if (!checked) check.mutate(undefined)
        else
          save.mutate({
            answers: q.questions.map((x) => ({ question_id: x.id, answer: answers[x.id] ?? '', ...(grades[x.id] ? { grade: grades[x.id] } : {}) })),
            practice: canPractice && practice,
          })
      }}
    >
      <div className="flex items-baseline justify-between gap-2">
        <p className="text-body font-medium text-ink">{q.title}</p>
        <Button variant="quiet" onClick={onClose}>
          <X size={14} aria-hidden /> Close
        </Button>
      </div>
      <ol className="mt-3 space-y-5">
        {q.questions.map((x, i) => {
          const key = checked?.questions[i]
          return (
            <li key={x.id} className="rounded-md border border-hairline bg-surface-1 p-4">
              <QuestionView
                n={i + 1}
                prompt={x.prompt}
                kind={x.kind}
                choices={x.choices}
                value={answers[x.id] ?? ''}
                locked={!!checked}
                onChange={(v) => setAnswers((a) => ({ ...a, [x.id]: v }))}
              />
              {key && (
                <Feedback
                  kind={x.kind}
                  answer={answers[x.id] ?? ''}
                  correct={key.answer ?? ''}
                  explanation={key.explanation ?? ''}
                  grade={graded[i] as QuizGrade | undefined}
                  onGrade={(g) => setGrades((all) => ({ ...all, [x.id]: g }))}
                />
              )}
            </li>
          )
        })}
      </ol>
      <div className="mt-4 space-y-3">
        {checked && pct != null && (
          <p className="text-body text-ink" aria-live="polite">
            Score <span className="numerals font-semibold">{pct}%</span>
            <span className="text-ink-subtle">
              {' '}
              · {pct >= PASS ? 'counts as a good revision' : pct >= 50 ? 'counts as a hard revision' : 'counts as forgotten: it comes back tomorrow'}
            </span>
          </p>
        )}
        {checked && ungraded && <p className="text-body-sm text-ink-subtle">Grade your short answers against the model answer to see the score.</p>}
        {canPractice && (
          <label className="flex items-start gap-2 text-body-sm text-ink-muted">
            <input type="checkbox" checked={practice} onChange={(e) => setPractice(e.target.checked)} className="mt-1 accent-primary" />
            <span>Count this as practice: raise the topic from Introduced to Practiced.</span>
          </label>
        )}
        <FormError error={check.error ?? save.error} />
        <div className="flex flex-wrap items-center gap-3">
          {!checked ? (
            <>
              <Button variant="primary" type="submit" disabled={check.isPending}>
                Check answers
              </Button>
              {unanswered > 0 && (
                <span className="text-body-sm text-ink-subtle">
                  {unanswered} unanswered {unanswered === 1 ? 'question counts' : 'questions count'} as wrong
                </span>
              )}
            </>
          ) : (
            <>
              <Button variant="primary" type="submit" disabled={ungraded || save.isPending}>
                Save result
              </Button>
              <Button variant="quiet" onClick={onClose}>
                Close without saving
              </Button>
            </>
          )}
        </div>
      </div>
    </form>
  )
}

function QuestionView({
  n,
  prompt,
  kind,
  choices,
  value,
  locked,
  onChange,
}: {
  n: number
  prompt: string
  kind: 'choice' | 'short'
  choices: string[]
  value: string
  locked: boolean
  onChange: (v: string) => void
}) {
  const id = useId()
  return (
    <fieldset disabled={locked} aria-labelledby={`${id}-q`}>
      <div id={`${id}-q`} className="flex gap-2 text-body text-ink">
        <span className="numerals text-ink-subtle">{n}.</span>
        <RichText text={prompt} inline />
      </div>
      {kind === 'choice' ? (
        <div className="mt-2 space-y-1.5 pl-5">
          {choices.map((c) => (
            <label key={c} className="flex cursor-pointer items-start gap-2 text-body-sm text-ink-muted has-[:checked]:text-ink">
              <input type="radio" name={id} value={c} checked={value === c} onChange={() => onChange(c)} className="mt-1 accent-primary" />
              <RichText text={c} inline />
            </label>
          ))}
        </div>
      ) : (
        <div className="mt-2 pl-5">
          <TextArea label="Your answer" rows={2} value={value} onChange={(e) => onChange(e.target.value)} />
        </div>
      )}
    </fieldset>
  )
}

function Feedback({
  kind,
  answer,
  correct,
  explanation,
  grade,
  onGrade,
}: {
  kind: 'choice' | 'short'
  answer: string
  correct: string
  explanation: string
  grade: QuizGrade | undefined
  onGrade: (g: QuizGrade) => void
}) {
  const shortToGrade = kind === 'short' && answer.trim()
  return (
    <div className="mt-3 space-y-1.5 border-t border-hairline pl-5 pt-3 text-body-sm">
      {grade && !shortToGrade && <GradeWord grade={grade} />}
      <p className="text-ink-muted">
        <span className="text-ink-subtle">{kind === 'choice' ? 'Answer: ' : 'Model answer: '}</span>
        <RichText text={correct} inline />
      </p>
      {explanation && (
        <p className="text-ink-subtle">
          <RichText text={explanation} inline />
        </p>
      )}
      {shortToGrade && (
        <div className="flex flex-wrap items-center gap-1.5 pt-1" role="group" aria-label="How your answer compares">
          <span className="mr-1 text-ink-subtle">Your answer was</span>
          {(['right', 'partly', 'wrong'] as const).map((g) => (
            <button
              key={g}
              type="button"
              aria-pressed={grade === g}
              onClick={() => onGrade(g)}
              className={`h-8 rounded-full border px-3 font-medium transition-colors duration-150 ${
                grade === g
                  ? 'border-primary bg-primary text-on-primary'
                  : 'border-hairline-strong bg-surface-1 text-ink-muted hover:border-primary hover:text-ink'
              }`}
            >
              {GRADE_WORD[g]}
            </button>
          ))}
        </div>
      )}
    </div>
  )
}

function GradeWord({ grade }: { grade: QuizGrade }) {
  const Icon = grade === 'wrong' ? X : Check
  const color = grade === 'right' ? 'text-success' : grade === 'partly' ? 'text-warning' : 'text-danger'
  return (
    <p className={`flex items-center gap-1 font-medium ${color}`}>
      <Icon size={14} aria-hidden /> {GRADE_WORD[grade]}
    </p>
  )
}

function QuizOutcome({ quiz, result, onClose }: { quiz: Quiz; result: QuizResult; onClose: () => void }) {
  const right = result.results.filter((r) => r.grade === 'right').length
  return (
    <div className="mt-4 rounded-md border border-hairline bg-surface-1 p-4" aria-live="polite">
      <p className="text-body text-ink">
        {quiz.title}: <span className="numerals font-semibold">{result.score_pct}%</span>
        <span className="text-ink-subtle">
          {' '}
          · {right} of {result.results.length} right
        </span>
      </p>
      {result.effects.length > 0 && (
        <ul className="mt-2 list-disc space-y-0.5 pl-5 text-body-sm text-ink-muted">
          {result.effects.map((e) => (
            <li key={e}>{effectWords(e)}</li>
          ))}
        </ul>
      )}
      {result.marked.length > 0 && (
        <p className="mt-2 text-body-sm text-ink-subtle">Ticked: {result.marked.map((m) => m.item).join('; ')}</p>
      )}
      <p className="mt-2 text-caption text-ink-subtle">Undo on Changes takes the whole result back.</p>
      <Button className="mt-3" onClick={onClose}>
        Done
      </Button>
    </div>
  )
}

function effectWords(effect: string): string {
  if (effect === 'raised to practiced') return 'Raised to Practiced.'
  const rev = /^revision \((\w+)\)$/.exec(effect)
  if (rev) return `Counted as a revision (${rev[1]}).`
  const marked = /^(\d+) item\(s\) marked$/.exec(effect)
  if (marked) return `${marked[1]} ${marked[1] === '1' ? 'item' : 'items'} ticked on the roadmap.`
  return effect
}

// --- Writing a quiz -------------------------------------------------------------------------

const blank = (): QuestionFields => ({ kind: 'choice', prompt: '', choices: ['', ''], answer: '', explanation: '', concept: '', outcome: '' })

function QuizEditorLoader(props: { quizId: number; topicId: number; concepts: string[]; outcomes: string[]; onDone: () => void }) {
  const quiz = useQuery({ queryKey: ['quiz', props.quizId, 'key'], queryFn: () => api.quiz(props.quizId, true) })
  if (!quiz.data) return quiz.isError ? <FormError error={quiz.error} /> : null
  return <QuizEditor {...props} quiz={quiz.data} />
}

function QuizEditor({
  topicId,
  quiz,
  concepts,
  outcomes,
  onDone,
}: {
  topicId: number
  quiz?: Quiz
  concepts: string[]
  outcomes: string[]
  onDone: () => void
}) {
  const [title, setTitle] = useState(quiz?.title ?? '')
  const [questions, setQuestions] = useState<QuestionFields[]>(
    quiz?.questions.map((q) => ({
      kind: q.kind,
      prompt: q.prompt,
      choices: q.choices.length ? q.choices : q.kind === 'choice' ? ['', ''] : [],
      answer: q.answer ?? '',
      explanation: q.explanation ?? '',
      concept: q.concept,
      outcome: q.outcome,
    })) ?? [blank()],
  )
  const [warnings, setWarnings] = useState<string[]>([])
  const save = useWrite(
    (body: QuizFields) => (quiz ? api.editQuiz(quiz.id, body) : api.createQuiz(topicId, body)),
    (saved) => {
      if (saved.warnings?.length) setWarnings(saved.warnings)
      else onDone()
    },
  )
  const set = (i: number, patch: Partial<QuestionFields>) => setQuestions((qs) => qs.map((q, j) => (j === i ? { ...q, ...patch } : q)))
  const ties = [
    { value: '', label: 'Nothing in particular' },
    ...outcomes.map((o) => ({ value: `outcome:${o}`, label: `Outcome: ${o}` })),
    ...concepts.map((c) => ({ value: `concept:${c}`, label: `Concept: ${c}` })),
  ]

  if (warnings.length)
    return (
      <div className="mt-4 space-y-3">
        <p className="text-body text-ink">Saved. A few things to consider:</p>
        <Warnings items={warnings} />
        <Button onClick={onDone}>Done</Button>
      </div>
    )

  return (
    <form
      className="mt-4 space-y-5"
      aria-label={quiz ? `Edit ${quiz.title}` : 'Write a quiz'}
      onSubmit={(e) => {
        e.preventDefault()
        save.mutate({
          title,
          questions: questions.map((q) => ({
            ...q,
            choices: q.kind === 'choice' ? q.choices.map((c) => c.trim()).filter(Boolean) : [],
          })),
        })
      }}
    >
      <TextInput label="Title" value={title} placeholder="Optional: named after the topic" onChange={(e) => setTitle(e.target.value)} />
      <ol className="space-y-4">
        {questions.map((q, i) => {
          const tie = q.outcome ? `outcome:${q.outcome}` : q.concept ? `concept:${q.concept}` : ''
          const choices = q.choices.map((c) => c.trim()).filter(Boolean)
          return (
            <li key={i} className="space-y-3 rounded-md border border-hairline bg-surface-1 p-4">
              <div className="flex items-center justify-between gap-2">
                <p className="text-body-sm font-medium text-ink">Question {i + 1}</p>
                <IconButton label={`Remove question ${i + 1}`} disabled={questions.length === 1} onClick={() => setQuestions((qs) => qs.filter((_, j) => j !== i))}>
                  <X size={15} aria-hidden />
                </IconButton>
              </div>
              <div className="grid gap-3 sm:grid-cols-2">
                <Select
                  label="Kind"
                  value={q.kind}
                  options={[
                    { value: 'choice', label: 'Multiple choice' },
                    { value: 'short', label: 'Short answer' },
                  ]}
                  onChange={(kind) => set(i, { kind, choices: kind === 'choice' && q.choices.length < 2 ? ['', ''] : q.choices })}
                />
                <Select
                  label="Checks"
                  value={tie}
                  options={ties}
                  onChange={(v) =>
                    set(i, {
                      concept: v.startsWith('concept:') ? v.slice(8) : '',
                      outcome: v.startsWith('outcome:') ? v.slice(8) : '',
                    })
                  }
                />
              </div>
              <TextArea label="Question" rows={2} value={q.prompt} onChange={(e) => set(i, { prompt: e.target.value })} />
              {q.kind === 'choice' ? (
                <>
                  <ListEditor label="Choices" items={q.choices} onChange={(c) => set(i, { choices: c })} addLabel="Add a choice" hint="Two to five." />
                  <Select
                    label="Right answer"
                    value={choices.includes(q.answer) ? q.answer : ''}
                    options={[{ value: '', label: 'Pick the right choice' }, ...choices.map((c) => ({ value: c, label: c }))]}
                    onChange={(answer) => set(i, { answer })}
                  />
                </>
              ) : (
                <TextArea label="Model answer" rows={2} value={q.answer} onChange={(e) => set(i, { answer: e.target.value })} />
              )}
              <TextInput label="Explanation" hint="Shown after answering. Optional." value={q.explanation} onChange={(e) => set(i, { explanation: e.target.value })} />
            </li>
          )
        })}
      </ol>
      {questions.length < 10 && (
        <Button variant="quiet" onClick={() => setQuestions((qs) => [...qs, blank()])}>
          <Plus size={14} aria-hidden /> Add a question
        </Button>
      )}
      <FormError error={save.error} />
      <div className="flex gap-2">
        <Button variant="primary" type="submit" disabled={save.isPending}>
          {quiz ? 'Save changes' : 'Save quiz'}
        </Button>
        <Button variant="quiet" onClick={onDone}>
          Cancel
        </Button>
      </div>
    </form>
  )
}
