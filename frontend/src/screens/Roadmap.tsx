import { useQuery } from '@tanstack/react-query'
import { ChevronRight, FileText } from 'lucide-react'
import { useState } from 'react'
import { Link } from 'react-router-dom'
import { ScreenHeader } from '../components/Layout'
import { MasteryChip, MasteryPips } from '../components/Mastery'
import { ProgressBar } from '../components/ProgressBar'
import { DeleteGoal } from '../components/DeleteGoal'
import { ResourceList, TopicSources } from '../components/Sources'
import { RichText } from '../components/RichText'
import { TopicDetail } from '../components/TopicDetail'
import { AgentPhrase, EmptyState, ErrorState, SkeletonRows } from '../components/States'
import { api, type GoalSnapshot, type GoalTree, type ModuleNode, type TopicNode } from '../lib/api'
import { hours, pct, signedPct } from '../lib/format'
import { useJustChanged, useSelectedGoal } from '../lib/hooks'
import { plainText } from '../lib/text'
import { hasDetail } from '../lib/topics'

export function GoalPicker({ list, selected, select }: { list: GoalSnapshot[]; selected: GoalSnapshot | null; select: (id: number) => void }) {
  if (list.length < 2 || !selected) return null
  return (
    <label className="flex items-center gap-2 text-body-sm text-ink-subtle">
      Goal
      <select
        value={selected.goal_id}
        onChange={(e) => select(Number(e.target.value))}
        className="h-8 rounded-md border border-hairline bg-surface-1 px-2 text-ink hover:border-hairline-strong"
      >
        {list.map((g) => (
          <option key={g.goal_id} value={g.goal_id}>
            {g.title}
          </option>
        ))}
      </select>
    </label>
  )
}

export function RoadmapScreen() {
  const { goals, list, selected, select } = useSelectedGoal()
  const tree = useQuery({
    queryKey: ['tree', selected?.goal_id],
    queryFn: () => api.tree(selected!.goal_id),
    enabled: selected != null,
  })

  return (
    <>
      <ScreenHeader title="Roadmap">
        <GoalPicker list={list} selected={selected} select={select} />
      </ScreenHeader>
      {goals.isPending ? (
        <SkeletonRows />
      ) : goals.isError ? (
        <ErrorState error={goals.error} onRetry={() => void goals.refetch()} />
      ) : !selected ? (
        <EmptyState
          title="No goal yet"
          body="Give your agent the roadmaps, books, blogs or courses you want to learn from. It drafts a goal and roadmap here for you to approve."
          phrase={'Use the build_roadmap prompt with these resources:\n- <link to a roadmap or course>\n- <book title or PDF>'}
        />
      ) : tree.isPending ? (
        <SkeletonRows />
      ) : tree.isError ? (
        <ErrorState error={tree.error} onRetry={() => void tree.refetch()} />
      ) : (
        <GoalView tree={tree.data} snapshot={selected} />
      )}
    </>
  )
}

function GoalView({ tree, snapshot }: { tree: GoalTree; snapshot: GoalSnapshot }) {
  const changed = useJustChanged(tree.coverage_pct)
  const resources = useQuery({ queryKey: ['resources', tree.id], queryFn: () => api.resources(tree.id) })
  const counts = snapshot.topics_by_mastery
  return (
    <div className="max-w-[880px]">
      <section className="pt-8 pb-6" aria-labelledby="goal-title">
        <div className="flex flex-wrap items-center gap-x-3 gap-y-1">
          <h2 id="goal-title" className="text-title text-ink">
            {tree.title}
          </h2>
          <span
            className={`rounded-xs border px-1.5 py-px text-caption ${
              tree.status === 'draft' ? 'border-warning/40 text-warning' : 'border-hairline text-ink-subtle'
            }`}
          >
            {tree.status === 'draft' ? 'Draft' : `Active · v${tree.version}`}
          </span>
          {tree.target_date && (
            <span className="text-body-sm text-ink-subtle">
              Target {new Date(tree.target_date).toLocaleDateString(undefined, { month: 'short', day: 'numeric', year: 'numeric' })}
            </span>
          )}
        </div>

        <div className={`mt-5 rounded-md ${changed}`}>
          <p className="flex flex-wrap items-baseline gap-x-3 tabular">
            <span className="text-display text-ink">{pct(tree.coverage_pct)}</span>
            <span className="text-body text-ink-subtle">
              covered · {hours(tree.hours_covered)} of {hours(tree.hours_total)}
            </span>
            {snapshot.today.coverage_delta_pct > 0 && (
              <span className="text-body text-success">{signedPct(snapshot.today.coverage_delta_pct)} today</span>
            )}
          </p>
          <div className="mt-3 max-w-[520px]">
            <ProgressBar value={tree.coverage_pct} label="Goal coverage" />
          </div>
          <ul className="mt-3 flex flex-wrap gap-x-5 gap-y-1 text-body-sm text-ink-subtle tabular" aria-label="Topics by mastery">
            <li className="flex items-center gap-1.5"><MasteryPips level={3} /> {counts.applied} applied</li>
            <li className="flex items-center gap-1.5"><MasteryPips level={2} /> {counts.practiced} practiced</li>
            <li className="flex items-center gap-1.5"><MasteryPips level={1} /> {counts.introduced} introduced</li>
            <li className="flex items-center gap-1.5"><MasteryPips level={0} /> {counts.not_started} not started</li>
          </ul>
        </div>

        {snapshot.open_proposals > 0 && (
          <p className="mt-6 max-w-[620px] rounded-md border border-hairline bg-surface-1 px-4 py-3 text-body-sm text-ink-muted">
            {snapshot.open_proposals === 1 ? 'One change to this roadmap waits' : `${snapshot.open_proposals} changes to this roadmap wait`}{' '}
            for your approval.{' '}
            <Link to="/changes" className="text-primary-hover underline underline-offset-2 hover:text-ink">
              Review on Changes
            </Link>
          </p>
        )}

        {tree.status === 'draft' && <DraftBanner gaps={tree.gaps ?? []} />}
      </section>

      {tree.modules.length === 0 ? (
        <EmptyState
          title="No modules yet"
          body="Your agent adds modules and topics while drafting the roadmap."
          phrase="Draft the modules and topics for this goal from the resources I gave you."
        />
      ) : (
        <ol className="border-t border-hairline">
          {tree.modules.map((m, i) => (
            <ModuleRow key={m.id} module={m} index={i} defaultOpen={i === 0} />
          ))}
        </ol>
      )}
      {resources.data && resources.data.length > 0 && <ResourceList resources={resources.data} />}
      <DeleteGoal goal={{ id: tree.id, title: tree.title }} />
    </div>
  )
}

function DraftBanner({ gaps }: { gaps: string[] }) {
  if (gaps.length === 0)
    return (
      <div className="mt-6 max-w-[620px] rounded-md border border-warning/30 bg-surface-1 p-4">
        <p className="text-body text-ink">This roadmap is a draft and waits for your approval.</p>
        <p className="mt-1 text-body-sm text-ink-subtle">
          Open a topic to see what you'll learn and how. Ask your agent for changes until it looks right, then approve
          it. Progress starts counting once it is active.
        </p>
        <AgentPhrase phrase="The roadmap looks good. Approve and activate it." />
      </div>
    )
  return (
    <div className="mt-6 max-w-[620px] rounded-md border border-warning/30 bg-surface-1 p-4">
      <p className="text-body text-ink">
        This draft needs more detail before you can approve it ({gaps.length} {gaps.length === 1 ? 'gap' : 'gaps'}).
      </p>
      <p className="mt-1 text-body-sm text-ink-subtle">
        Each topic should say what to understand, what you'll be able to do and how to proceed, not just link to a page.
      </p>
      <details className="mt-3 text-body-sm text-ink-muted">
        <summary className="cursor-pointer text-ink-subtle hover:text-ink">Show what's missing</summary>
        <ul className="mt-2 list-disc space-y-1 pl-5 marker:text-ink-subtle">
          {gaps.slice(0, 30).map((g) => (
            <li key={g}>{g}</li>
          ))}
          {gaps.length > 30 && <li>and {gaps.length - 30} more</li>}
        </ul>
      </details>
      <AgentPhrase phrase="Fill in the missing detail in my draft roadmap: concepts, outcomes and how to proceed for every topic." />
    </div>
  )
}

function ModuleRow({ module, index, defaultOpen }: { module: ModuleNode; index: number; defaultOpen: boolean }) {
  const [open, setOpen] = useState(defaultOpen)
  const changed = useJustChanged(module.coverage_pct)
  const panelId = `module-${module.id}`
  return (
    <li className="border-b border-hairline">
      <button
        type="button"
        aria-expanded={open}
        aria-controls={panelId}
        onClick={() => setOpen((o) => !o)}
        className={`grid w-full grid-cols-[16px_1fr_auto] items-center gap-3 rounded-sm py-3.5 text-left transition-colors duration-150 hover:bg-surface-1 md:grid-cols-[16px_1fr_180px_56px] ${changed}`}
      >
        <ChevronRight
          size={16}
          aria-hidden
          className={`text-ink-subtle transition-transform duration-150 ${open ? 'rotate-90' : ''}`}
        />
        <span className="min-w-0">
          <span className="block truncate text-heading text-ink">
            <span className="mr-2 text-ink-subtle tabular">{index + 1}</span>
            {module.title}
          </span>
          {module.milestone && <span className="mt-0.5 block truncate text-body-sm text-ink-subtle">{module.milestone}</span>}
        </span>
        <span className="hidden md:block">
          <ProgressBar value={module.coverage_pct} label={`${module.title} coverage`} size="sm" />
        </span>
        <span className="text-right text-body-sm text-ink-muted tabular">{pct(module.coverage_pct)}</span>
      </button>
      {open && (
        <div id={panelId} className="pb-3 pl-7">
          {module.guide_md && (
            <RichText text={module.guide_md} className="mb-3 max-w-[68ch] text-body-sm text-ink-subtle" />
          )}
          <ul>
            {module.topics.map((t) => (
              <TopicRow key={t.id} topic={t} />
            ))}
          </ul>
        </div>
      )}
    </li>
  )
}

/** Hours a topic counts for: its own estimate, or its subtopics' total when it has any. */
const countedHours = (t: TopicNode): number =>
  t.subtopics.length ? t.subtopics.reduce((sum, s) => sum + countedHours(s), 0) : t.est_hours

function TopicRow({ topic, depth = 0 }: { topic: TopicNode; depth?: number }) {
  const changed = useJustChanged(topic.mastery)
  const [open, setOpen] = useState(false)
  const detail = hasDetail(topic)
  const detailId = `topic-detail-${topic.id}`
  const titleClass = `min-w-0 text-body md:truncate ${depth ? 'text-ink-subtle' : 'text-ink-muted'}`
  return (
    <li>
      <div
        className={`grid grid-cols-[1fr_auto] items-center gap-3 rounded-sm py-1.5 pr-1 md:grid-cols-[1fr_120px_56px] ${changed}`}
        style={{ paddingLeft: depth * 20 }}
      >
        <span className="min-w-0">
          <span className="flex min-w-0 items-center gap-2">
            {detail ? (
              <button
                type="button"
                aria-expanded={open}
                aria-controls={detailId}
                onClick={() => setOpen((o) => !o)}
                className="-ml-1 flex min-w-0 items-center gap-1 rounded-sm px-1 text-left transition-colors duration-150 hover:bg-surface-1 hover:text-ink"
              >
                <ChevronRight
                  size={13}
                  aria-hidden
                  className={`shrink-0 text-ink-subtle transition-transform duration-150 ${open ? 'rotate-90' : ''}`}
                />
                <span className={titleClass}>{topic.title}</span>
              </button>
            ) : (
              <span className={titleClass}>{topic.title}</span>
            )}
            {topic.has_note && (
              <Link
                to={`/notes?topic=${topic.id}`}
                className="grid size-6 shrink-0 place-items-center rounded-sm text-ink-subtle transition-colors duration-150 hover:bg-surface-2 hover:text-ink"
                aria-label={`Open notes for ${topic.title}`}
                title="Open notes"
              >
                <FileText size={13} aria-hidden />
              </Link>
            )}
          </span>
          {!open && topic.description && topic.subtopics.length > 0 && (
            <span className="mt-0.5 block truncate text-body-sm text-ink-subtle">{plainText(topic.description)}</span>
          )}
          <TopicSources sources={topic.sources} />
        </span>
        {topic.subtopics.length === 0 ? <MasteryChip level={topic.mastery} /> : <span className="hidden md:block" />}
        <span className="hidden text-right text-body-sm text-ink-subtle tabular md:block">{hours(countedHours(topic))}</span>
      </div>
      {open && (
        <div style={{ paddingLeft: depth * 20 + 18 }}>
          <TopicDetail topic={topic} id={detailId} />
        </div>
      )}
      {topic.subtopics.length > 0 && (
        <ul>
          {topic.subtopics.map((s) => (
            <TopicRow key={s.id} topic={s} depth={depth + 1} />
          ))}
        </ul>
      )}
    </li>
  )
}
