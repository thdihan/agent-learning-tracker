import { useQuery } from '@tanstack/react-query'
import { Download, FileArchive, History, Pencil, Plus, Printer, Search, X } from 'lucide-react'
import { useEffect, useState } from 'react'
import { Link, useSearchParams } from 'react-router-dom'
import { Button } from '../components/Form'
import { ScreenHeader } from '../components/Layout'
import { NoteEditor } from '../components/NoteEditor'
import { QuizPanel } from '../components/Quiz'
import { RichText } from '../components/RichText'
import { Markdown } from '../components/markdown/Markdown'
import { EmptyState, ErrorState, SkeletonRows } from '../components/States'
import { api, authedUrl, type GoalTree, type NoteDetail, type NoteHit, type NoteModuleGroup } from '../lib/api'
import { relativeTime, stripTitle } from '../lib/format'
import { useColorScheme, useSelectedGoal } from '../lib/hooks'
import { GoalPicker } from '../components/GoalPicker'
import { allNodes, leafTopics } from '../lib/lines'

const ORGANISE_PHRASE = 'Organise these notes into my sheet for <topic>:\n<paste your raw notes>'

export function NotesScreen() {
  const { goals, list, selected, select } = useSelectedGoal()
  const [params, setParams] = useSearchParams()
  const [query, setQuery] = useState('')
  const goalId = selected?.goal_id
  const sheets = useQuery({ queryKey: ['notes', goalId], queryFn: () => api.notes(goalId!), enabled: goalId != null })

  const firstTopic = sheets.data?.[0]?.sheets[0]?.topic_id ?? null
  const topicId = Number(params.get('topic')) || firstTopic
  const openTopic = (id: number) => {
    const next = new URLSearchParams(params)
    next.set('topic', String(id))
    setParams(next)
  }

  return (
    <>
      <ScreenHeader title="Notes">
        <div className="flex flex-wrap items-center gap-3">
          <GoalPicker list={list} selected={selected} select={select} />
          {goalId != null && sheets.data && sheets.data.length > 0 && <ExportMenu goalId={goalId} />}
        </div>
      </ScreenHeader>
      {goals.isPending || (goalId != null && sheets.isPending) ? (
        <SkeletonRows />
      ) : goals.isError ? (
        <ErrorState error={goals.error} onRetry={() => void goals.refetch()} />
      ) : sheets.isError ? (
        <ErrorState error={sheets.error} onRetry={() => void sheets.refetch()} />
      ) : !selected || !sheets.data || (sheets.data.length === 0 && !params.get('topic')) ? (
        <EmptyState
          title="No notes yet"
          body="Write a Markdown sheet for a topic yourself, or send raw notes to your agent: it organises them into one sheet per topic, with examples and diagrams. Sheets are saved in your notes git repo."
          phrase={ORGANISE_PHRASE}
        >
          {selected && <NewSheet goalId={selected.goal_id} onOpen={openTopic} />}
        </EmptyState>
      ) : (
        <div className="grid gap-8 pt-6 lg:grid-cols-[260px_minmax(0,1fr)]">
          <aside className="lg:sticky lg:top-6 lg:max-h-[calc(100dvh-48px)] lg:self-start lg:overflow-y-auto">
            <SearchBox value={query} onChange={setQuery} />
            <div className="mb-4">
              <NewSheet goalId={selected.goal_id} onOpen={openTopic} />
            </div>
            {query.trim() ? (
              <SearchResults goalId={selected.goal_id} query={query} onOpen={(id) => { openTopic(id); setQuery('') }} />
            ) : (
              <SheetList groups={sheets.data} current={topicId} onOpen={openTopic} />
            )}
          </aside>
          {topicId ? <NoteReader key={topicId} topicId={topicId} goalId={selected.goal_id} /> : null}
        </div>
      )}
    </>
  )
}

function SearchBox({ value, onChange }: { value: string; onChange: (v: string) => void }) {
  return (
    <div className="relative mb-4">
      <Search size={14} aria-hidden className="pointer-events-none absolute top-1/2 left-2.5 -translate-y-1/2 text-ink-tertiary" />
      <input
        type="text"
        role="searchbox"
        enterKeyHint="search"
        value={value}
        onChange={(e) => onChange(e.target.value)}
        onKeyDown={(e) => e.key === 'Escape' && onChange('')}
        placeholder="Search notes"
        aria-label="Search notes"
        className="h-8 w-full rounded-md border border-hairline bg-surface-1 pr-8 pl-8 text-body-sm text-ink placeholder:text-ink-subtle hover:border-hairline-strong focus:border-primary"
      />
      {value && (
        <button
          type="button"
          onClick={() => onChange('')}
          aria-label="Clear search"
          className="absolute top-1/2 right-1.5 grid size-6 -translate-y-1/2 place-items-center rounded-sm text-ink-subtle hover:bg-surface-2 hover:text-ink"
        >
          <X size={14} aria-hidden />
        </button>
      )}
    </div>
  )
}

function useDebounced<T>(value: T, ms: number): T {
  const [out, setOut] = useState(value)
  useEffect(() => {
    const t = setTimeout(() => setOut(value), ms)
    return () => clearTimeout(t)
  }, [value, ms])
  return out
}

/** Search snippets mark matches as «word»; Markdown syntax is dropped for display. */
function Snippet({ text }: { text: string }) {
  const plain = text
    .replace(/```[\w-]*/g, ' ')
    .replace(/^\s*#{1,6}\s+/gm, '')
    .replace(/[*_`>]/g, '')
    .replace(/\s+/g, ' ')
    .trim()
  const parts = plain.split(/«([^«»]*)»/)
  return (
    <>
      {parts.map((p, i) =>
        i % 2 ? (
          <mark key={i} className="rounded-xs bg-primary/25 px-0.5 text-ink">
            {p}
          </mark>
        ) : (
          <span key={i}>{p}</span>
        ),
      )}
    </>
  )
}

function SearchResults({ goalId, query, onOpen }: { goalId: number; query: string; onOpen: (id: number) => void }) {
  const q = useDebounced(query.trim(), 200)
  const hits = useQuery({
    queryKey: ['note-search', goalId, q],
    queryFn: () => api.searchNotes(q, goalId),
    enabled: /\w/.test(q),
    placeholderData: (prev) => prev,
  })
  if (!/\w/.test(q) || hits.isPending) return <p className="text-body-sm text-ink-subtle">Searching…</p>
  if (hits.isError) return <p className="text-body-sm text-ink-subtle">{hits.error.message}</p>
  if (hits.data.length === 0) return <p className="text-body-sm text-ink-subtle">No sheet mentions “{q}”.</p>
  return (
    <ul className="space-y-1" aria-label="Search results">
      {hits.data.map((h: NoteHit) => (
        <li key={h.topic_id}>
          <button
            type="button"
            onClick={() => onOpen(h.topic_id)}
            className="w-full rounded-sm px-2.5 py-2 text-left transition-colors duration-150 hover:bg-surface-1"
          >
            <span className="block text-body-sm text-ink">{h.title}</span>
            <span className="block text-caption text-ink-subtle">{h.module}</span>
            <span className="mt-1 line-clamp-3 block text-caption text-ink-muted">
              <Snippet text={h.snippet} />
            </span>
          </button>
        </li>
      ))}
    </ul>
  )
}

function SheetList({ groups, current, onOpen }: { groups: NoteModuleGroup[]; current: number | null; onOpen: (id: number) => void }) {
  return (
    <nav aria-label="Note sheets" className="space-y-5">
      {groups.map((g) => (
        <section key={g.module_id}>
          <h2 className="px-2.5 pb-1 text-caption font-medium text-ink-subtle">{g.module}</h2>
          <ul>
            {g.sheets.map((sh) => (
              <li key={sh.topic_id}>
                <button
                  type="button"
                  onClick={() => onOpen(sh.topic_id)}
                  aria-current={sh.topic_id === current ? 'page' : undefined}
                  className={`flex w-full items-baseline justify-between gap-3 rounded-sm py-1.5 pr-2.5 text-left text-body-sm transition-colors duration-150 ${
                    sh.subtopic ? 'pl-6' : 'pl-2.5'
                  } ${sh.topic_id === current ? 'bg-surface-2 text-ink' : 'text-ink-muted hover:bg-surface-1 hover:text-ink'}`}
                >
                  <span className="min-w-0 wrap-anywhere">{sh.title}</span>
                  <span className="shrink-0 text-caption text-ink-subtle tabular">{sh.words.toLocaleString()} w</span>
                </button>
              </li>
            ))}
          </ul>
        </section>
      ))}
    </nav>
  )
}

function findNode(tree: GoalTree | undefined, id: number) {
  for (const m of tree?.modules ?? []) {
    const hit = allNodes(m.topics).find((t) => t.id === id)
    if (hit) return hit
  }
  return null
}

function findTopic(tree: GoalTree | undefined, id: number): string | null {
  return findNode(tree, id)?.title ?? null
}

/** Start a sheet for a topic that has none: pick it, and the editor opens. */
function NewSheet({ goalId, onOpen }: { goalId: number; onOpen: (id: number) => void }) {
  const tree = useQuery({ queryKey: ['tree', goalId], queryFn: () => api.tree(goalId) })
  const [picking, setPicking] = useState(false)
  const options = (tree.data?.modules ?? []).map((m) => ({
    module: m,
    topics: leafTopics(m.topics).filter((t) => !t.has_note),
  }))
  if (!options.some((o) => o.topics.length)) return null
  if (!picking)
    return (
      <Button onClick={() => setPicking(true)}>
        <Plus size={15} aria-hidden /> New sheet
      </Button>
    )
  return (
    <select
      autoFocus
      aria-label="Topic for the new sheet"
      value=""
      onChange={(e) => {
        if (e.target.value) onOpen(Number(e.target.value))
        setPicking(false)
      }}
      onBlur={() => setPicking(false)}
      className="h-9 w-full rounded-md border border-hairline-strong bg-surface-1 px-2.5 text-body-sm text-ink hover:border-ink-subtle"
    >
      <option value="">Choose a topic…</option>
      {options.map(
        (o) =>
          o.topics.length > 0 && (
            <optgroup key={o.module.id} label={o.module.title}>
              {o.topics.map((t) => (
                <option key={t.id} value={t.id}>
                  {t.title}
                </option>
              ))}
            </optgroup>
          ),
      )}
    </select>
  )
}

function NoteReader({ topicId, goalId }: { topicId: number; goalId: number }) {
  const note = useQuery({ queryKey: ['note', topicId], queryFn: () => api.note(topicId) })
  const tree = useQuery({ queryKey: ['tree', goalId], queryFn: () => api.tree(goalId) })
  const [writing, setWriting] = useState(false)
  const [params] = useSearchParams()
  const node = findNode(tree.data, topicId)
  if (note.isPending) return <SkeletonRows rows={6} />
  if (note.isError) {
    const title = findTopic(tree.data, topicId)
    if (writing && title)
      return (
        <div className="min-w-0">
          <h2 className="mb-4 text-title text-ink">{title}</h2>
          <NoteEditor topicId={topicId} initial={`# ${title}\n\n`} dir="" onDone={() => setWriting(false)} />
        </div>
      )
    return (
      <EmptyState
        title={title ? `“${title}” has no sheet yet` : 'This topic has no sheet yet'}
        body="Write it yourself, or ask your agent to organise your raw notes into it."
        phrase={ORGANISE_PHRASE}
      >
        {title && (
          <Button variant="primary" onClick={() => setWriting(true)}>
            <Pencil size={14} aria-hidden /> Write this sheet
          </Button>
        )}
        {node && node.children.length === 0 && (
          <QuizPanel
            topicId={topicId}
            title={node.title}
            mastery={node.mastery}
            concepts={node.concepts ?? []}
            outcomes={node.outcomes ?? []}
            startFirst={params.get('quiz') === 'take'}
          />
        )}
      </EmptyState>
    )
  }
  return <NoteArticle note={note.data} />
}

function NoteArticle({ note }: { note: NoteDetail }) {
  const [params] = useSearchParams()
  const [showHistory, setShowHistory] = useState(false)
  const [editing, setEditing] = useState(false)
  const scheme = useColorScheme()
  return (
    <article className="min-w-0 pb-10" aria-labelledby="note-title">
      <header className="mb-6 max-w-[68ch] border-b text-[1rem] border-hairline pb-4">
        <p className="text-caption text-ink-subtle">{note.module}</p>
        <div className="mt-1 flex flex-wrap items-center justify-between gap-2">
          <h2 id="note-title" className="text-title text-ink">
            {note.title}
          </h2>
          {!editing && (
            <Button onClick={() => setEditing(true)}>
              <Pencil size={14} aria-hidden /> Edit sheet
            </Button>
          )}
        </div>
        <p className="mt-2 flex flex-wrap items-center gap-x-3 gap-y-1 text-caption text-ink-subtle tabular">
          <span>{note.words.toLocaleString()} words</span>
          <span aria-hidden>·</span>
          <span>Updated {relativeTime(note.updated_at)}</span>
          <span aria-hidden>·</span>
          <span className="font-mono">{note.path}</span>
          {note.history.length > 0 && (
            <button
              type="button"
              onClick={() => setShowHistory((v) => !v)}
              aria-expanded={showHistory}
              className="inline-flex items-center gap-1 rounded-sm px-1 text-ink-subtle hover:text-ink"
            >
              <History size={12} aria-hidden />
              {note.history.length === 1 ? '1 version' : `${note.history.length} versions`}
            </button>
          )}
        </p>
        {showHistory && (
          <ol className="mt-3 space-y-1 rounded-md border border-hairline bg-surface-1 p-3 text-caption" aria-label="Versions">
            {note.history.map((h) => (
              <li key={h.commit} className="grid grid-cols-[80px_1fr_auto] gap-3">
                <span className="font-mono text-ink-subtle">{h.commit.slice(0, 7)}</span>
                <span className="wrap-anywhere text-ink-muted">{h.message}</span>
                <span className="text-ink-subtle tabular">{relativeTime(new Date(h.time * 1000).toISOString())}</span>
              </li>
            ))}
          </ol>
        )}
      </header>
      {!editing && <StillOpen note={note} />}
      {editing ? (
        <NoteEditor topicId={note.topic_id} initial={note.markdown} dir={note.dir} onDone={() => setEditing(false)} />
      ) : (
        <div className="prose-note">
          <Markdown markdown={stripTitle(note.markdown, note.title)} dir={note.dir} theme={scheme} />
        </div>
      )}
      {!editing && (
        <QuizPanel
          topicId={note.topic_id}
          title={note.title}
          mastery={note.mastery}
          concepts={note.concepts}
          outcomes={note.outcomes}
          startFirst={params.get('quiz') === 'take'}
        />
      )}
    </article>
  )
}

/** The topic's open concepts and outcomes, live from the roadmap: the note's to-do list. */
function StillOpen({ note }: { note: NoteDetail }) {
  const open = [...note.open_outcomes.map((x) => ({ kind: 'Outcome', x })), ...note.open_concepts.map((x) => ({ kind: 'Concept', x }))]
  if (open.length === 0) {
    return note.mastery > 0 ? (
      <p className="mb-6 max-w-[68ch] text-body-sm text-ink-subtle">Every concept and outcome of this topic is ticked on the roadmap.</p>
    ) : null
  }
  return (
    <section aria-labelledby="still-open" className="mb-6 max-w-[68ch] rounded-md border border-hairline bg-surface-1 p-4 text-body-sm">
      <div className="flex flex-wrap items-baseline justify-between gap-2">
        <h3 id="still-open" className="font-display font-bold text-ink">
          Still to do
        </h3>
        <Link to="/roadmap" className="text-caption text-ink-subtle underline underline-offset-2 hover:text-ink">
          Tick items off on the Roadmap
        </Link>
      </div>
      <ul className="mt-2 space-y-1">
        {open.map(({ kind, x }) => (
          <li key={kind + x} className="flex gap-2 text-ink-muted">
            <span className="w-16 shrink-0 text-caption leading-5 text-ink-subtle">{kind}</span>
            <RichText text={x} inline />
          </li>
        ))}
      </ul>
    </section>
  )
}

function ExportMenu({ goalId }: { goalId: number }) {
  const btn =
    'inline-flex h-8 items-center gap-1.5 rounded-md border border-hairline bg-surface-1 px-2.5 text-body-sm text-ink-muted transition-colors duration-150 hover:border-hairline-strong hover:text-ink'
  return (
    <div className="flex items-center gap-2" role="group" aria-label="Export notes">
      <Link to={`/notes/print?goal=${goalId}`} target="_blank" className={btn}>
        <Printer size={14} aria-hidden /> PDF
      </Link>
      <a href={authedUrl(`/api/goals/${goalId}/notes/export.md`)} className={btn} download>
        <Download size={14} aria-hidden /> Markdown
      </a>
      <a href={authedUrl(`/api/goals/${goalId}/notes/export.zip`)} className={btn} download aria-label="Markdown and diagrams as a zip">
        <FileArchive size={14} aria-hidden /> Zip
      </a>
    </div>
  )
}
