import { useQuery } from '@tanstack/react-query'
import { ChevronRight, FileText } from 'lucide-react'
import { useState } from 'react'
import { Link } from 'react-router-dom'
import { ScreenHeader } from '../components/Layout'
import { LineBullet } from '../components/LineBullet'
import { MasteryChip, StationMark } from '../components/Mastery'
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
import { leafTopics, lineColor } from '../lib/lines'
import { MASTERY_LABELS } from '../lib/mastery'
import type { MasteryLevel } from '../lib/api'

export function GoalPicker({ list, selected, select }: { list: GoalSnapshot[]; selected: GoalSnapshot | null; select: (id: number) => void }) {
  if (list.length < 2 || !selected) return null
  return (
    <label className="flex min-w-[13rem] flex-1 items-center justify-end gap-2 text-body-sm text-ink-subtle md:flex-none">
      <span className="sr-only md:not-sr-only">Goal</span>
      <select
        value={selected.goal_id}
        onChange={(e) => select(Number(e.target.value))}
        className="h-9 w-full min-w-0 rounded-md border border-hairline-strong bg-surface-1 px-2.5 text-ink hover:border-ink-subtle md:w-auto"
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
      <section className="pt-8 pb-8" aria-labelledby="goal-title">
        <div className="flex flex-wrap items-center gap-x-3 gap-y-2">
          <h2 id="goal-title" className="text-title text-ink">
            {tree.title}
          </h2>
          <span
            className={`inline-flex h-6 items-center rounded-full px-2.5 text-caption font-semibold ${
              tree.status === 'draft' ? 'bg-signal text-on-signal' : 'border border-hairline-strong text-ink-subtle'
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

        <div className={`mt-6 rounded-md ${changed}`}>
          <p className="flex flex-wrap items-baseline gap-x-3">
            <span className="numerals text-display text-ink">{pct(tree.coverage_pct)}</span>
            <span className="text-body text-ink-subtle tabular">
              covered · {hours(tree.hours_covered)} of {hours(tree.hours_total)}
            </span>
            {snapshot.today.coverage_delta_pct > 0 && (
              <span className="numerals text-body font-semibold text-success">{signedPct(snapshot.today.coverage_delta_pct)} today</span>
            )}
          </p>
          <div className="mt-3 max-w-[560px]">
            <ProgressBar value={tree.coverage_pct} label="Goal coverage" />
          </div>
          <ul className="mt-4 flex flex-wrap gap-x-5 gap-y-1.5 text-body-sm text-ink-muted" aria-label="Topics by mastery">
            {([3, 2, 1, 0] as MasteryLevel[]).map((l) => (
              <li key={l} className="flex items-center gap-1.5">
                <StationMark level={l} color={l === 0 ? 'var(--color-ink-tertiary)' : 'var(--color-ink-muted)'} />
                <span className="numerals font-bold text-ink">{[counts.not_started, counts.introduced, counts.practiced, counts.applied][l]}</span>
                {MASTERY_LABELS[l].toLowerCase()}
              </li>
            ))}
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
        <ol className="space-y-3">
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
  const color = lineColor(index)
  const stations = leafTopics(module.topics)
  return (
    <li className="rounded-lg border border-hairline bg-surface-1">
      <button
        type="button"
        aria-expanded={open}
        aria-controls={panelId}
        onClick={() => setOpen((o) => !o)}
        className={`grid w-full grid-cols-[auto_1fr_auto] items-center gap-x-4 rounded-lg px-4 py-4 text-left transition-colors duration-150 hover:bg-surface-2/60 md:px-5 ${changed}`}
      >
        <LineBullet index={index} size="lg" />
        <span className="min-w-0">
          <span className="block font-display text-heading text-ink">{module.title}</span>
          {module.milestone && <span className="mt-0.5 block text-body-sm text-ink-subtle">{module.milestone}</span>}
          <StationStrip topics={stations} color={color} />
        </span>
        <span className="flex items-center gap-2">
          <span className="numerals text-heading font-extrabold text-ink">{pct(module.coverage_pct)}</span>
          <ChevronRight
            size={18}
            aria-hidden
            className={`text-ink-subtle transition-transform duration-150 ${open ? 'rotate-90' : ''}`}
          />
        </span>
      </button>
      {open && (
        <div id={panelId} className="border-t border-hairline px-4 pt-4 pb-3 md:px-5">
          {module.guide_md && (
            <RichText text={module.guide_md} className="mb-4 max-w-[68ch] text-body-sm text-ink-muted" />
          )}
          {/* The module's line runs down through its topics, one station each. */}
          <ul className="relative" style={{ ['--line' as string]: color }}>
            <span aria-hidden className="absolute top-4 bottom-4 left-[13px] w-[5px] rounded-full bg-[var(--line)]" />
            {module.topics.map((t) => (
              <TopicRow key={t.id} topic={t} color={color} />
            ))}
          </ul>
        </div>
      )}
    </li>
  )
}

/** Every topic of a module as a station on a short line: the map at a glance. */
function StationStrip({ topics, color }: { topics: TopicNode[]; color: string }) {
  if (!topics.length) return null
  const started = topics.filter((t) => t.mastery > 0).length
  return (
    <span className="relative mt-2.5 inline-flex max-w-full flex-wrap items-center gap-[7px]" role="img" aria-label={`${started} of ${topics.length} topics started`}>
      <span aria-hidden className="absolute top-1/2 right-1 left-1 h-[4px] -translate-y-1/2 rounded-full opacity-50" style={{ backgroundColor: color }} />
      {topics.map((t) => (
        <span key={t.id} className="relative">
          <StationMark level={t.mastery} color={color} size={13} />
        </span>
      ))}
    </span>
  )
}

/** Hours a topic counts for: its own estimate, or its subtopics' total when it has any. */
const countedHours = (t: TopicNode): number =>
  t.subtopics.length ? t.subtopics.reduce((sum, s) => sum + countedHours(s), 0) : t.est_hours

function TopicRow({ topic, color, depth = 0 }: { topic: TopicNode; color: string; depth?: number }) {
  const changed = useJustChanged(topic.mastery)
  const [open, setOpen] = useState(false)
  const detail = hasDetail(topic)
  const detailId = `topic-detail-${topic.id}`
  const parent = topic.subtopics.length > 0
  const titleClass = `min-w-0 ${parent ? 'font-display text-body font-bold text-ink' : depth ? 'text-body text-ink-muted' : 'text-body text-ink'}`
  return (
    <li className="relative">
      <div className={`grid grid-cols-[32px_1fr_auto] items-start gap-x-3 rounded-md py-2 pr-1 md:grid-cols-[32px_1fr_auto_56px] ${changed}`}>
        {/* Station on the line; a topic with subtopics is an interchange. */}
        <span className="relative z-10 flex h-6 items-center justify-center">
          {parent ? (
            <span className="h-[14px] w-[24px] rounded-full border-[3px] bg-surface-1" style={{ borderColor: color }} aria-hidden />
          ) : (
            <StationMark level={topic.mastery} color={color} size={depth ? 15 : 19} />
          )}
        </span>
        <span className="min-w-0" style={{ paddingLeft: depth * 18 }}>
          <span className="flex min-w-0 items-center gap-2">
            {detail ? (
              <button
                type="button"
                aria-expanded={open}
                aria-controls={detailId}
                onClick={() => setOpen((o) => !o)}
                className="-ml-1 flex min-w-0 items-center gap-1 rounded-sm px-1 py-0.5 text-left transition-colors duration-150 hover:bg-surface-2"
              >
                <span className={titleClass}>{topic.title}</span>
                <ChevronRight
                  size={14}
                  aria-hidden
                  className={`shrink-0 text-ink-subtle transition-transform duration-150 ${open ? 'rotate-90' : ''}`}
                />
              </button>
            ) : (
              <span className={`${titleClass} py-0.5`}>{topic.title}</span>
            )}
            {topic.has_note && (
              <Link
                to={`/notes?topic=${topic.id}`}
                className="grid size-7 shrink-0 place-items-center rounded-sm text-ink-subtle transition-colors duration-150 hover:bg-surface-2 hover:text-ink"
                aria-label={`Open notes for ${topic.title}`}
                title="Open notes"
              >
                <FileText size={14} aria-hidden />
              </Link>
            )}
          </span>
          {!open && topic.description && parent && (
            <span className="mt-0.5 block text-body-sm text-ink-subtle md:truncate">{plainText(topic.description)}</span>
          )}
          <TopicSources sources={topic.sources} />
          {open && <TopicDetail topic={topic} id={detailId} />}
        </span>
        {parent ? <span /> : <MasteryChip level={topic.mastery} color={color} />}
        <span className="hidden pt-0.5 text-right numerals text-body-sm text-ink-subtle md:block">{hours(countedHours(topic))}</span>
      </div>
      {parent && (
        <ul>
          {topic.subtopics.map((s) => (
            <TopicRow key={s.id} topic={s} color={color} depth={depth + 1} />
          ))}
        </ul>
      )}
    </li>
  )
}
