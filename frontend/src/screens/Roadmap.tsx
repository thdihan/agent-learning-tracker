import { useQuery } from '@tanstack/react-query'
import { BookOpen, Check, ChevronRight, FileText, Pencil, Plus, Scissors } from 'lucide-react'
import { useMemo, useState } from 'react'
import { Link } from 'react-router-dom'
import { ScreenHeader } from '../components/Layout'
import { LineBullet } from '../components/LineBullet'
import { MasteryChip, StationMark } from '../components/Mastery'
import { ProgressBar } from '../components/ProgressBar'
import { DeleteGoal } from '../components/DeleteGoal'
import { PauseGoal } from '../components/PauseGoal'
import { RoadmapShelf } from '../components/RoadmapShelf'
import { ResourceList, TopicSources } from '../components/Sources'
import { RichText } from '../components/RichText'
import { TopicDetail } from '../components/TopicDetail'
import { Button, FormError, Warnings } from '../components/Form'
import { AddResource, UnlinkResource } from '../components/AddResource'
import { AddToToday } from '../components/PlanEdit'
import { GoalForm, ModuleForm, RowControls, SplitForm, TooBig, TopicForm } from '../components/RoadmapEdit'
import { AgentPhrase, EmptyState, ErrorState, SkeletonRows } from '../components/States'
import { api, type GoalSnapshot, type GoalTree, type ModuleNode, type TopicNode } from '../lib/api'
import { hours, pct, signedPct } from '../lib/format'
import { useJustChanged, useSelectedGoal } from '../lib/hooks'
import { plainText } from '../lib/text'
import { hasDetail } from '../lib/topics'
import { leafTopics, lineColor } from '../lib/lines'
import { MASTERY_LABELS } from '../lib/mastery'
import type { MasteryLevel } from '../lib/api'
import { RoadmapEditContext, useRoadmapEdit } from '../lib/roadmapEdit'
import { useWrite } from '../lib/useWrite'

export function RoadmapScreen() {
  const { goals, list, selected, select } = useSelectedGoal()
  const tree = useQuery({
    queryKey: ['tree', selected?.goal_id],
    queryFn: () => api.tree(selected!.goal_id),
    enabled: selected != null,
  })

  const [creating, setCreating] = useState(false)
  const newGoal = (
    <GoalForm
      onDone={(id) => {
        setCreating(false)
        select(id)
      }}
      onCancel={() => setCreating(false)}
    />
  )

  return (
    <>
      <ScreenHeader title="Roadmap">
        {selected && !creating && list.length < 2 && (
          <Button onClick={() => setCreating(true)}>
            <Plus size={15} aria-hidden /> New roadmap
          </Button>
        )}
      </ScreenHeader>
      {list.length >= 2 && (
        <RoadmapShelf list={list} selected={selected} select={select} onNew={creating ? undefined : () => setCreating(true)} />
      )}
      {creating && selected && <div className="max-w-[880px] pt-6">{newGoal}</div>}
      {goals.isPending ? (
        <SkeletonRows />
      ) : goals.isError ? (
        <ErrorState error={goals.error} onRetry={() => void goals.refetch()} />
      ) : !selected ? (
        <EmptyState
          title="No roadmap yet"
          body="Start one yourself and add its modules and topics, or give your agent the roadmaps, books, blogs or courses you want to learn from: it drafts a goal and roadmap here for you to approve."
          phrase={
            'Use the build_roadmap prompt with these resources:\n- <link to a roadmap or course>\n- <book title or PDF>'
          }
        >
          {creating ? (
            newGoal
          ) : (
            <Button variant="primary" onClick={() => setCreating(true)}>
              <Plus size={15} aria-hidden /> New roadmap
            </Button>
          )}
        </EmptyState>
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
  const resources = useQuery({
    queryKey: ['resources', tree.id],
    queryFn: () => api.resources(tree.id),
  })
  const counts = snapshot.topics_by_mastery
  // A draft is yours to shape, so it opens ready to edit; an active roadmap opens to read.
  const [editing, setEditing] = useState(tree.status === 'draft')
  const [editingGoal, setEditingGoal] = useState(false)
  const [addingModule, setAddingModule] = useState(false)
  const today = useQuery({
    queryKey: ['plan', tree.id],
    queryFn: () => api.plan(tree.id),
    enabled: tree.status === 'active',
  })
  const inToday = useMemo(
    () =>
      tree.status === 'active' && !tree.paused
        ? new Set((today.data?.blocks ?? []).flatMap((b) => (b.topic_id != null ? [b.topic_id] : [])))
        : null,
    [tree.status, tree.paused, today.data],
  )
  const [showSources, setShowSources] = useState(false)
  const ctx = { editing, maxHours: tree.max_topic_hours ?? 2, goalId: tree.id, inToday, showSources }
  const sourceCount = resources.data?.length ?? 0
  return (
    <RoadmapEditContext.Provider value={ctx}>
      <div>
        <section className="pt-8 pb-6" aria-labelledby="goal-title">
          {editingGoal ? (
            <GoalForm
              goalId={tree.id}
              initial={{
                title: tree.title,
                description: tree.description ?? '',
                target_date: tree.target_date,
                hours_per_week: tree.hours_per_week ?? null,
              }}
              onDone={() => setEditingGoal(false)}
              onCancel={() => setEditingGoal(false)}
            />
          ) : (
            <div className="flex flex-wrap items-center gap-x-3 gap-y-2">
              <h2 id="goal-title" className="text-title text-ink">
                {tree.title}
              </h2>
              <span
                className={`inline-flex h-6 items-center rounded-full px-2.5 text-caption font-semibold ${
                  tree.status === 'draft' ? 'bg-signal text-on-signal' : 'border border-hairline-strong text-ink-subtle'
                }`}
              >
                {tree.status === 'draft' ? 'Draft' : tree.paused ? `Paused · v${tree.version}` : `Active · v${tree.version}`}
              </span>
              {tree.target_date && (
                <span className="text-body-sm text-ink-subtle">
                  Target{' '}
                  {new Date(tree.target_date).toLocaleDateString(undefined, {
                    month: 'short',
                    day: 'numeric',
                    year: 'numeric',
                  })}
                </span>
              )}
              <span className="flex w-full flex-wrap gap-2 xl:w-auto xl:flex-1 xl:justify-end">
                {tree.status === 'active' && !editing && <PauseGoal goalId={tree.id} paused={!!tree.paused} />}
                {editing && (
                  <Button variant="quiet" className="h-9" onClick={() => setEditingGoal(true)}>
                    <Pencil size={14} aria-hidden /> Edit goal
                  </Button>
                )}
                <Button aria-pressed={showSources} onClick={() => setShowSources((v) => !v)}>
                  <BookOpen size={14} aria-hidden />
                  {showSources ? 'Hide sources' : `Sources${sourceCount ? ` (${sourceCount})` : ''}`}
                </Button>
                <Button aria-pressed={editing} onClick={() => setEditing((e) => !e)}>
                  {editing ? <Check size={15} aria-hidden /> : <Pencil size={14} aria-hidden />}
                  {editing ? 'Done editing' : 'Edit roadmap'}
                </Button>
              </span>
            </div>
          )}

          {tree.paused && (
            <p className="mt-3 max-w-[68ch] text-body-sm text-ink-muted">
              Paused: its progress and notes stay, but it gets no daily plans and your daily hours go to your other
              roadmaps. Resume it any time.
            </p>
          )}
          {tree.status === 'draft' && (
            <DraftBanner goalId={tree.id} gaps={tree.gaps ?? []} empty={tree.modules.length === 0} />
          )}
        </section>

        {/* Wide screens: the map takes the width, the summary stays in view on the right. */}
        <div className="grid gap-x-10 gap-y-6 xl:grid-cols-[minmax(0,1fr)_300px] 2xl:grid-cols-[minmax(0,1fr)_340px]">
        <aside aria-label="Roadmap summary" className="xl:sticky xl:top-6 xl:col-start-2 xl:row-start-1 xl:self-start">
          <div className={`rounded-md ${changed}`}>
            <p className="flex flex-wrap items-baseline gap-x-3">
              <span className="numerals text-display text-ink">{pct(tree.coverage_pct)}</span>
              <span className="text-body text-ink-subtle tabular">
                covered · {hours(tree.hours_covered)} of {hours(tree.hours_total)}
              </span>
              {snapshot.today.coverage_delta_pct > 0 && (
                <span className="numerals text-body font-semibold text-success">
                  {signedPct(snapshot.today.coverage_delta_pct)} today
                </span>
              )}
            </p>
            <div className="mt-3 max-w-[560px] xl:max-w-none">
              <ProgressBar value={tree.coverage_pct} label="Goal coverage" />
            </div>
            <ul
              className="mt-4 flex flex-wrap gap-x-5 gap-y-1.5 text-body-sm text-ink-muted"
              aria-label="Topics by mastery"
            >
              {([3, 2, 1, 0] as MasteryLevel[]).map((l) => (
                <li key={l} className="flex items-center gap-1.5">
                  <StationMark level={l} color={l === 0 ? 'var(--color-ink-tertiary)' : 'var(--color-ink-muted)'} />
                  <span className="numerals font-bold text-ink">
                    {[counts.not_started, counts.introduced, counts.practiced, counts.applied][l]}
                  </span>
                  {MASTERY_LABELS[l].toLowerCase()}
                </li>
              ))}
            </ul>
          </div>

          {snapshot.open_proposals > 0 && (
            <p className="mt-6 max-w-[620px] rounded-md border border-hairline bg-surface-1 px-4 py-3 text-body-sm text-ink-muted xl:max-w-none">
              {snapshot.open_proposals === 1
                ? 'One change to this roadmap waits'
                : `${snapshot.open_proposals} changes to this roadmap wait`}{' '}
              for your approval.{' '}
              <Link to="/changes" className="text-primary-hover underline underline-offset-2 hover:text-ink">
                Review on Changes
              </Link>
            </p>
          )}

        </aside>

        <div className="min-w-0 xl:col-start-1 xl:row-start-1">
        {tree.modules.length === 0 && !addingModule ? (
          <EmptyState
            title="No modules yet"
            body="A module is one stage of the goal, like a line on a transit map, ending in something you build. Add the first one yourself, or ask your agent to draft them."
            phrase="Draft the modules and topics for this goal from the resources I gave you."
          >
            <Button variant="primary" onClick={() => setAddingModule(true)}>
              <Plus size={15} aria-hidden /> Add module
            </Button>
          </EmptyState>
        ) : (
          <ol className="space-y-3">
            {tree.modules.map((m, i) => (
              <ModuleRow key={m.id} module={m} index={i} count={tree.modules.length} defaultOpen={i === 0} />
            ))}
          </ol>
        )}
        {(editing || addingModule) &&
          (addingModule ? (
            <div className="mt-3">
              <ModuleForm onDone={() => setAddingModule(false)} onCancel={() => setAddingModule(false)} />
            </div>
          ) : (
            tree.modules.length > 0 && (
              <Button className="mt-3" onClick={() => setAddingModule(true)}>
                <Plus size={15} aria-hidden /> Add module
              </Button>
            )
          ))}
        {showSources && resources.data && (
          <ResourceList
            resources={resources.data}
            action={(r) => (editing ? <UnlinkResource resourceId={r.id} title={r.title} /> : null)}
          >
            <AddResource goalId={tree.id} />
          </ResourceList>
        )}
        <DeleteGoal goal={{ id: tree.id, title: tree.title }} />
        </div>
        </div>
      </div>
    </RoadmapEditContext.Provider>
  )
}

function ApproveButton({ goalId }: { goalId: number }) {
  const approve = useWrite(() => api.approveGoal(goalId))
  return (
    <div className="mt-4 space-y-2">
      <Button variant="primary" disabled={approve.isPending} onClick={() => approve.mutate(undefined)}>
        <Check size={15} aria-hidden /> {approve.isPending ? 'Approving…' : 'Approve roadmap'}
      </Button>
      <FormError error={approve.error} />
    </div>
  )
}

function DraftBanner({ goalId, gaps, empty }: { goalId: number; gaps: string[]; empty: boolean }) {
  if (empty)
    return (
      <div className="mt-6 max-w-[620px] rounded-md border border-warning/30 bg-surface-1 p-4">
        <p className="text-body text-ink">This roadmap is a draft. Add its modules and topics below.</p>
        <p className="mt-1 text-body-sm text-ink-subtle">
          Keep each topic to at most two hours, so a single topic fits one day's plan. Approve the roadmap when it looks
          right; progress starts counting then.
        </p>
      </div>
    )
  if (gaps.length === 0)
    return (
      <div className="mt-6 max-w-[620px] rounded-md border border-warning/30 bg-surface-1 p-4">
        <p className="text-body text-ink">This roadmap is a draft and waits for your approval.</p>
        <p className="mt-1 text-body-sm text-ink-subtle">
          Open a topic to see what you'll learn and how. Edit it yourself or ask your agent for changes until it looks
          right, then approve it. Progress starts counting once it is active.
        </p>
        <ApproveButton goalId={goalId} />
      </div>
    )
  return (
    <div className="mt-6 max-w-[620px] rounded-md border border-warning/30 bg-surface-1 p-4">
      <p className="text-body text-ink">
        Some topics are thin ({gaps.length} {gaps.length === 1 ? 'suggestion' : 'suggestions'}).
      </p>
      <p className="mt-1 text-body-sm text-ink-subtle">
        A topic works best when it says what to understand, what you'll be able to do and how to proceed. An agent must
        fill these in; you can approve without them.
      </p>
      <details className="mt-3 text-body-sm text-ink-muted">
        <summary className="cursor-pointer text-ink-subtle hover:text-ink">Show what's thin</summary>
        <ul className="mt-2 list-disc space-y-1 pl-5 marker:text-ink-subtle">
          {gaps.slice(0, 30).map((g) => (
            <li key={g}>{g}</li>
          ))}
          {gaps.length > 30 && <li>and {gaps.length - 30} more</li>}
        </ul>
      </details>
      <ApproveButton goalId={goalId} />
      <AgentPhrase phrase="Fill in the missing detail in my draft roadmap: concepts, outcomes and how to proceed for every topic." />
    </div>
  )
}

function ModuleRow({
  module,
  index,
  count,
  defaultOpen,
}: {
  module: ModuleNode
  index: number
  count: number
  defaultOpen: boolean
}) {
  const { editing } = useRoadmapEdit()
  const [open, setOpen] = useState(defaultOpen)
  const [form, setForm] = useState<'edit' | 'topic' | null>(null)
  const changed = useJustChanged(module.coverage_pct)
  const panelId = `module-${module.id}`
  const color = lineColor(index)
  const stations = leafTopics(module.topics)
  const showPanel = open || editing
  return (
    <li className="rounded-lg border border-hairline bg-surface-1">
      <button
        type="button"
        aria-expanded={showPanel}
        aria-controls={panelId}
        onClick={() => setOpen((o) => !o)}
        disabled={editing}
        className={`grid w-full grid-cols-[auto_1fr_auto] items-center gap-x-4 rounded-lg px-4 py-4 text-left transition-colors duration-150 enabled:hover:bg-surface-2/60 md:px-5 ${changed}`}
      >
        <LineBullet index={index} size="lg" />
        <span className="min-w-0">
          <span className="block font-display text-heading text-ink">{module.title}</span>
          {module.milestone && <span className="mt-0.5 block text-body-sm text-ink-subtle">{module.milestone}</span>}
          <StationStrip topics={stations} color={color} />
        </span>
        <span className="flex items-center gap-2">
          <span className="numerals text-heading font-extrabold text-ink">{pct(module.coverage_pct)}</span>
          {!editing && (
            <ChevronRight
              size={18}
              aria-hidden
              className={`text-ink-subtle transition-transform duration-150 ${open ? 'rotate-90' : ''}`}
            />
          )}
        </span>
      </button>
      {showPanel && (
        <div id={panelId} className="border-t border-hairline px-4 pt-4 pb-3 md:px-5">
          {editing && form !== 'edit' && (
            <div className="mb-3 flex flex-wrap items-center justify-between gap-2">
              <Button variant="quiet" onClick={() => setForm('edit')}>
                <Pencil size={14} aria-hidden /> Edit module
              </Button>
              <RowControls
                name={module.title}
                first={index === 0}
                last={index === count - 1}
                onMove={(d) => api.moveModule(module.id, d)}
                onRemove={() => api.removeModule(module.id)}
              />
            </div>
          )}
          {form === 'edit' && (
            <ModuleForm
              moduleId={module.id}
              initial={{
                title: module.title,
                milestone: module.milestone,
                guide_md: module.guide_md ?? '',
              }}
              onDone={() => setForm(null)}
              onCancel={() => setForm(null)}
            />
          )}
          {module.guide_md && form !== 'edit' && (
            <RichText text={module.guide_md} className="mb-4 max-w-[68ch] text-body-sm text-ink-muted" />
          )}
          {/* The module's line runs down through its topics, one station each. */}
          {module.topics.length > 0 && (
            <ul className="relative" style={{ ['--line' as string]: color }}>
              <span aria-hidden className="absolute top-4 bottom-4 left-[13px] w-[5px] rounded-full bg-[var(--line)]" />
              {module.topics.map((t, i) => (
                <TopicRow
                  key={t.id}
                  topic={t}
                  color={color}
                  moduleId={module.id}
                  first={i === 0}
                  last={i === module.topics.length - 1}
                />
              ))}
            </ul>
          )}
          {editing &&
            (form === 'topic' ? (
              <TopicForm moduleId={module.id} onDone={() => setForm(null)} onCancel={() => setForm(null)} />
            ) : (
              <Button variant="quiet" className="mt-1" onClick={() => setForm('topic')}>
                <Plus size={14} aria-hidden /> Add topic
              </Button>
            ))}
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

function TopicRow({
  topic,
  color,
  moduleId,
  first,
  last,
  depth = 0,
}: {
  topic: TopicNode
  color: string
  moduleId: number
  first: boolean
  last: boolean
  depth?: number
}) {
  const { editing, goalId, inToday, showSources } = useRoadmapEdit()
  const changed = useJustChanged(topic.mastery)
  const [open, setOpen] = useState(false)
  const [form, setForm] = useState<'edit' | 'sub' | 'split' | null>(null)
  const [advice, setAdvice] = useState<string[]>([])
  const detail = hasDetail(topic)
  const detailId = `topic-detail-${topic.id}`
  const parent = topic.subtopics.length > 0
  const canSplit = depth === 0 && !parent
  const titleClass = `min-w-0 ${parent ? 'font-display text-body font-bold text-ink' : depth ? 'text-body text-ink-muted' : 'text-body text-ink'}`
  const close = (warnings: string[] = []) => {
    setForm(null)
    setAdvice(warnings)
  }
  return (
    <li className="relative">
      <div
        className={`grid grid-cols-[32px_minmax(0,1fr)] items-start gap-x-3 rounded-md py-2 pr-1 transition-colors duration-150 hover:bg-surface-2/40 md:grid-cols-[32px_minmax(0,1fr)_auto_56px] ${changed}`}
      >
        {/* Station on the line; a topic with subtopics is an interchange. */}
        <span className="relative z-10 flex h-6 items-center justify-center">
          {parent ? (
            <span
              className="h-[14px] w-[24px] rounded-full border-[3px] bg-surface-1"
              style={{ borderColor: color }}
              aria-hidden
            />
          ) : (
            <StationMark level={topic.mastery} color={color} size={depth ? 15 : 19} />
          )}
        </span>
        <span className="min-w-0" style={{ paddingLeft: depth * 18 }}>
          <span className="flex min-w-0 items-start gap-2">
            {detail ? (
              <button
                type="button"
                aria-expanded={open}
                aria-controls={detailId}
                onClick={() => setOpen((o) => !o)}
                className="-ml-1 flex min-w-0 items-start gap-1 rounded-sm px-1 py-0.5 text-left transition-colors duration-150 hover:bg-surface-2"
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
            {inToday && !topic.subtopics.length && (
              <AddToToday goalId={goalId} topicId={topic.id} inPlan={inToday.has(topic.id)} compact title={topic.title} />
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
            <span className="mt-0.5 block wrap-anywhere text-body-sm text-ink-subtle">
              {plainText(topic.description)}
            </span>
          )}
          {!parent && (
            <span className="mt-1 flex items-center gap-2 md:hidden">
              <MasteryChip level={topic.mastery} color={color} />
              <span className="numerals text-body-sm text-ink-subtle">{hours(countedHours(topic))}</span>
            </span>
          )}
          <TooBig topic={topic} onSplit={canSplit ? () => setForm('split') : undefined} />
          {showSources && <TopicSources sources={topic.sources} />}
          {open && <TopicDetail topic={topic} id={detailId} />}
        </span>
        <span className="hidden md:block">{parent ? null : <MasteryChip level={topic.mastery} color={color} />}</span>
        <span className="hidden pt-0.5 text-right numerals text-body-sm text-ink-subtle md:block">
          {hours(countedHours(topic))}
        </span>
      </div>
      {(editing || form !== null || advice.length > 0) && (
        <div className="relative z-10 pb-1" style={{ paddingLeft: 44 + depth * 18 }}>
          {editing && form === null && (
            <RowControls
              name={topic.title}
              first={first}
              last={last}
              onMove={(d) => api.moveTopic(topic.id, d)}
              onRemove={() => api.removeTopic(topic.id)}
            >
              <Button variant="quiet" onClick={() => setForm('edit')}>
                <Pencil size={14} aria-hidden /> Edit
              </Button>
              {depth === 0 && (
                <Button variant="quiet" onClick={() => setForm('sub')}>
                  <Plus size={14} aria-hidden /> Subtopic
                </Button>
              )}
              {canSplit && (
                <Button variant="quiet" onClick={() => setForm('split')}>
                  <Scissors size={14} aria-hidden /> Split
                </Button>
              )}
              {!topic.has_note && (
                <Link
                  to={`/notes?goal=${goalId}&topic=${topic.id}`}
                  className="inline-flex h-8 items-center gap-1.5 rounded-sm px-2 text-body-sm text-ink-subtle transition-colors duration-150 hover:bg-surface-2 hover:text-ink"
                >
                  <FileText size={14} aria-hidden /> Write notes
                </Link>
              )}
            </RowControls>
          )}
          {advice.length > 0 && form === null && (
            <div className="mt-1">
              <p className="text-body-sm text-ink-subtle">Saved. An agent would also be asked to:</p>
              <Warnings items={advice} />
            </div>
          )}
          {form === 'edit' && <TopicForm topic={topic} onDone={close} onCancel={() => close()} />}
          {form === 'sub' && (
            <TopicForm moduleId={moduleId} parentId={topic.id} onDone={close} onCancel={() => close()} />
          )}
          {form === 'split' && <SplitForm topic={topic} onDone={() => close()} onCancel={() => close()} />}
        </div>
      )}
      {parent && (
        <ul>
          {topic.subtopics.map((s, i) => (
            <TopicRow
              key={s.id}
              topic={s}
              color={color}
              moduleId={moduleId}
              depth={depth + 1}
              first={i === 0}
              last={i === topic.subtopics.length - 1}
            />
          ))}
        </ul>
      )}
    </li>
  )
}
