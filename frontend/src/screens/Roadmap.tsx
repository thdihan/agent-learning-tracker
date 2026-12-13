import { useQuery } from '@tanstack/react-query'
import { BookOpen, CalendarDays, Check, ChevronRight, Crosshair, FileJson, FileText, Pencil, Plus, Scissors } from 'lucide-react'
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
import { ItemProgress, TopicDetail } from '../components/TopicDetail'
import { Button, FormError, Warnings } from '../components/Form'
import { AddResource, UnlinkResource } from '../components/AddResource'
import { AddToToday } from '../components/PlanEdit'
import { GoalForm, ModuleForm, RowControls, SectionForm, SplitForm, TooBig, TopicForm } from '../components/RoadmapEdit'
import { FocusPickButton } from '../components/FocusPick'
import { RoadmapImport } from '../components/RoadmapImport'
import { Timeline } from '../components/Timeline'
import { AgentPhrase, EmptyState, ErrorState, SkeletonRows } from '../components/States'
import { api, type GoalSnapshot, type GoalTree, type ModuleNode, type TopicNode } from '../lib/api'
import { hours, pct, signedPct } from '../lib/format'
import { useJustChanged, useSelectedGoal } from '../lib/hooks'
import { plainText } from '../lib/text'
import { hasDetail } from '../lib/topics'
import { allNodes, leafTopics, lineColor } from '../lib/lines'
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
  const [importing, setImporting] = useState(false)
  const imported = (id: number) => {
    setImporting(false)
    select(id)
  }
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
        {!importing && (
          <Button variant="quiet" onClick={() => setImporting(true)}>
            <FileJson size={15} aria-hidden /> Import JSON
          </Button>
        )}
        {selected && !creating && list.length < 2 && (
          <Button onClick={() => setCreating(true)}>
            <Plus size={15} aria-hidden /> New roadmap
          </Button>
        )}
      </ScreenHeader>
      {list.length >= 2 && (
        <RoadmapShelf list={list} selected={selected} select={select} onNew={creating ? undefined : () => setCreating(true)} />
      )}
      {importing && (
        <div className="pt-6">
          <RoadmapImport onDone={imported} onCancel={() => setImporting(false)} />
        </div>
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
  const [showTimeline, setShowTimeline] = useState(false)
  const focusable = tree.status === 'active' && !tree.paused
  const ctx = {
    editing,
    maxHours: tree.max_topic_hours ?? 2,
    goalId: tree.id,
    inToday,
    showSources,
    focusable,
    trackable: tree.status === 'active',
  }
  const sourceCount = resources.data?.length ?? 0
  return (
    <RoadmapEditContext.Provider value={ctx}>
      <div>
        <section className="pt-8 pb-8" aria-labelledby="goal-title">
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
            <div>
              <h2 id="goal-title" className="text-title wrap-anywhere text-ink">
                {tree.title}
              </h2>
              <div className="mt-2.5 flex flex-wrap items-center gap-x-3 gap-y-2">
                <span
                  className={`inline-flex h-6 items-center rounded-full px-2.5 text-caption font-semibold ${
                    tree.status === 'draft'
                      ? 'bg-signal text-on-signal'
                      : tree.paused
                        ? 'border border-hairline-strong text-ink-subtle'
                        : 'border border-success/55 bg-success/10 text-success'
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
                <span className="flex w-full flex-wrap gap-2 sm:ml-auto sm:w-auto">
                  {tree.status === 'active' && !editing && <PauseGoal goalId={tree.id} paused={!!tree.paused} />}
                  {editing && (
                    <Button variant="quiet" className="h-9" onClick={() => setEditingGoal(true)}>
                      <Pencil size={14} aria-hidden /> Edit goal
                    </Button>
                  )}
                  {tree.modules.length > 0 && !editing && (
                    <Button aria-pressed={showTimeline} onClick={() => setShowTimeline((v) => !v)}>
                      <CalendarDays size={14} aria-hidden />
                      {showTimeline ? 'Show modules' : 'Timeline'}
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
            </div>
          )}

          {tree.paused && (
            <p className="mt-3 max-w-[68ch] text-body-sm text-ink-muted">
              Paused: its progress and notes stay, but it gets no daily plans and your daily hours go to your other
              roadmaps. Resume it any time.
            </p>
          )}
          <div className={`mt-6 rounded-md ${changed}`}>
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
            <div className="mt-3 max-w-[560px]">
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
            <p className="mt-6 max-w-[620px] rounded-md border border-hairline bg-surface-1 px-4 py-3 text-body-sm text-ink-muted">
              {snapshot.open_proposals === 1
                ? 'One change to this roadmap waits'
                : `${snapshot.open_proposals} changes to this roadmap wait`}{' '}
              for your approval.{' '}
              <Link to="/changes" className="text-primary-hover underline underline-offset-2 hover:text-ink">
                Review on Changes
              </Link>
            </p>
          )}

          {tree.status === 'draft' && (
            <DraftBanner goalId={tree.id} gaps={tree.gaps ?? []} empty={tree.modules.length === 0} />
          )}
        </section>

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
        ) : showTimeline && !editing ? (
          <Timeline goalId={tree.id} />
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

const dueDay = (iso: string) =>
  new Date(`${iso}T00:00:00Z`).toLocaleDateString(undefined, { weekday: 'short', month: 'short', day: 'numeric', timeZone: 'UTC' })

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
  const { editing, goalId, focusable } = useRoadmapEdit()
  const [open, setOpen] = useState(defaultOpen)
  const [form, setForm] = useState<'edit' | 'topic' | 'section' | null>(null)
  const changed = useJustChanged(module.coverage_pct)
  const panelId = `module-${module.id}`
  const color = lineColor(index)
  const stations = leafTopics(module.topics)
  const order = allNodes(module.topics)
  const ends = { first: order[0]?.id, last: order.at(-1)?.id }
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
          {module.target_date && (
            <span className="mt-0.5 block text-caption text-ink-subtle">Due {dueDay(module.target_date)}</span>
          )}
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
              targetDate={module.target_date ?? null}
              initial={{
                title: module.title,
                milestone: module.milestone,
                guide_md: module.guide_md ?? '',
              }}
              onDone={() => setForm(null)}
              onCancel={() => setForm(null)}
            />
          )}
          {form !== 'edit' && (module.guide_md || (focusable && stations.length > 0)) && (
            <div className="mb-4 flex flex-wrap items-start justify-between gap-x-6 gap-y-2">
              {module.guide_md ? (
                <RichText text={module.guide_md} className="max-w-[68ch] text-body-sm text-ink-muted" />
              ) : (
                <span />
              )}
              {focusable && stations.length > 0 && !editing && (
                <FocusPickButton goalId={goalId} pick={{ kind: 'module', id: module.id }} title={module.title} />
              )}
            </div>
          )}
          {/* The module's line runs down through its sections and topics, one station each. */}
          {module.topics.length > 0 && (
            <ul className="relative" style={{ ['--line' as string]: color }}>
              {/* Faded where nothing is covered yet; covered stretches are drawn solid by each row. */}
              <span
                aria-hidden
                className="absolute top-4 bottom-4 left-[13px] w-[5px] rounded-full bg-[var(--line)] opacity-25"
              />
              {module.topics.map((t, i) => (
                <NodeRow
                  key={t.id}
                  node={t}
                  color={color}
                  moduleId={module.id}
                  first={i === 0}
                  last={i === module.topics.length - 1}
                  ends={ends}
                />
              ))}
            </ul>
          )}
          {editing &&
            (form === 'section' ? (
              <SectionForm moduleId={module.id} onDone={() => setForm(null)} onCancel={() => setForm(null)} />
            ) : form === 'topic' ? (
              <TopicForm moduleId={module.id} onDone={() => setForm(null)} onCancel={() => setForm(null)} />
            ) : (
              <span className="mt-1 flex flex-wrap gap-1">
                <Button variant="quiet" onClick={() => setForm('section')}>
                  <Plus size={14} aria-hidden /> Add section
                </Button>
                <Button variant="quiet" onClick={() => setForm('topic')}>
                  <Plus size={14} aria-hidden /> Add topic
                </Button>
              </span>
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

type Ends = { first?: number; last?: number }

/** The solid part of the module's line through one row: drawn when that station is covered.
 * The first and last stations of the module stop it at the station's centre. */
function LineSegment({ id, covered, ends }: { id: number; covered: boolean; ends: Ends }) {
  if (!covered) return null
  const centre = 22 // py-2 + half the 28px station slot
  const first = id === ends.first
  const last = id === ends.last
  if (first && last) return null
  return (
    <span
      aria-hidden
      className="absolute left-[13px] w-[5px] bg-[var(--line)]"
      style={first ? { top: centre, bottom: 0 } : last ? { top: 0, height: centre } : { top: 0, bottom: 0 }}
    />
  )
}

/** A section or a topic of the roadmap. */
function NodeRow(props: {
  node: TopicNode
  color: string
  moduleId: number
  first: boolean
  last: boolean
  ends: Ends
  depth?: number
}) {
  return props.node.kind === 'section' ? <SectionRow {...props} /> : <TopicRow {...props} />
}

const ROW_GRID =
  'grid grid-cols-[32px_minmax(0,1fr)_60px] items-start gap-x-3 rounded-md py-2 pr-1 transition-colors duration-150 hover:bg-surface-2/40 md:grid-cols-[32px_minmax(0,1fr)_88px_112px_48px]'

/** A section groups topics: an interchange on the line, with its own topics below it. */
function SectionRow({
  node,
  color,
  moduleId,
  first,
  last,
  ends,
  depth = 0,
}: {
  node: TopicNode
  color: string
  moduleId: number
  first: boolean
  last: boolean
  ends: Ends
  depth?: number
}) {
  const { editing, goalId, focusable } = useRoadmapEdit()
  const [form, setForm] = useState<'edit' | 'topic' | 'section' | null>(null)
  const changed = useJustChanged(node.coverage_pct ?? 0)
  const count = node.topic_count ?? leafTopics(node.children).length
  // The line is solid through a section once the learner has reached its first topic.
  const reached = (leafTopics(node.children)[0]?.mastery ?? 0) > 0
  return (
    <li className="relative">
      <div className="relative">
      <LineSegment id={node.id} covered={reached} ends={ends} />
      <div className={`${ROW_GRID} ${changed}`}>
        <span className="relative z-10 flex h-7 items-center justify-center">
          <span
            className={`${depth ? 'h-[12px] w-[20px]' : 'h-[14px] w-[24px]'} rounded-full border-[3px] bg-surface-1`}
            style={{ borderColor: color }}
            aria-hidden
          />
        </span>
        <span className="min-w-0" style={{ paddingLeft: depth * 18 }}>
          <span className={`block py-0.5 font-display font-bold text-ink ${depth ? 'text-body' : 'text-body-lg'}`}>
            {node.title}
          </span>
          {node.description && (
            <span className="mt-0.5 block max-w-[68ch] wrap-anywhere text-body-sm text-ink-subtle">
              {plainText(node.description)}
            </span>
          )}
          <span className="mt-1 block text-caption text-ink-subtle md:hidden">
            {count} {count === 1 ? 'topic' : 'topics'} · {pct(node.coverage_pct ?? 0)}
          </span>
        </span>
        <span className="-mt-0.5 flex justify-end gap-0.5">
          {focusable && count > 0 && !editing ? (
            <FocusPickButton goalId={goalId} pick={{ kind: 'section', id: node.id }} title={node.title} compact />
          ) : (
            <span className="size-7" aria-hidden />
          )}
        </span>
        <span className="hidden pt-1 text-right text-body-sm text-ink-subtle md:block">
          <span className="numerals font-semibold text-ink">{pct(node.coverage_pct ?? 0)}</span> of {count}
        </span>
        <span className="hidden pt-1 text-right numerals text-body-sm text-ink-subtle md:block">
          {hours(node.est_hours)}
        </span>
      </div>
      {(editing || form !== null) && (
        <div className="relative z-10 pb-1" style={{ paddingLeft: 44 + depth * 18 }}>
          {editing && form === null && (
            <RowControls
              name={node.title}
              first={first}
              last={last}
              onMove={(d) => api.moveTopic(node.id, d)}
              onRemove={() => api.removeTopic(node.id)}
            >
              <Button variant="quiet" onClick={() => setForm('edit')}>
                <Pencil size={14} aria-hidden /> Edit
              </Button>
              <Button variant="quiet" onClick={() => setForm('topic')}>
                <Plus size={14} aria-hidden /> Topic
              </Button>
              {depth === 0 && (
                <Button variant="quiet" onClick={() => setForm('section')}>
                  <Plus size={14} aria-hidden /> Subsection
                </Button>
              )}
            </RowControls>
          )}
          {form === 'edit' && <SectionForm section={node} onDone={() => setForm(null)} onCancel={() => setForm(null)} />}
          {form === 'topic' && (
            <TopicForm moduleId={moduleId} parentId={node.id} onDone={() => setForm(null)} onCancel={() => setForm(null)} />
          )}
          {form === 'section' && (
            <SectionForm moduleId={moduleId} parentId={node.id} onDone={() => setForm(null)} onCancel={() => setForm(null)} />
          )}
        </div>
      )}
      </div>
      {node.children.length > 0 && (
        <ul>
          {node.children.map((c, i) => (
            <NodeRow
              key={c.id}
              node={c}
              color={color}
              moduleId={moduleId}
              depth={depth + 1}
              first={i === 0}
              last={i === node.children.length - 1}
              ends={ends}
            />
          ))}
        </ul>
      )}
      {node.children.length === 0 && !editing && (
        <p className="pb-2 text-body-sm text-ink-subtle" style={{ paddingLeft: 44 + depth * 18 }}>
          No topics yet. Add them in Edit roadmap.
        </p>
      )}
    </li>
  )
}

/** An atomic topic: one thing to learn, at most a day's work. */
function TopicRow({
  node: topic,
  color,
  first,
  last,
  ends,
  depth = 0,
}: {
  node: TopicNode
  color: string
  moduleId: number
  first: boolean
  last: boolean
  ends: Ends
  depth?: number
}) {
  const { editing, goalId, inToday, showSources, focusable, trackable } = useRoadmapEdit()
  const changed = useJustChanged(topic.mastery)
  const [open, setOpen] = useState(false)
  const [form, setForm] = useState<'edit' | 'split' | null>(null)
  const [advice, setAdvice] = useState<string[]>([])
  const detail = hasDetail(topic)
  const detailId = `topic-detail-${topic.id}`
  const titleClass = `min-w-0 text-body ${depth ? 'text-ink-muted' : 'text-ink'}`
  const rounds = topic.rounds ?? 0
  const inFocus = topic.focus && topic.focus.status !== 'closed' ? topic.focus : null
  const close = (warnings: string[] = []) => {
    setForm(null)
    setAdvice(warnings)
  }
  return (
    <li className="relative">
      <LineSegment id={topic.id} covered={topic.mastery > 0} ends={ends} />
      <div className={`${ROW_GRID} ${changed} ${inFocus && inFocus.status !== 'proposed' ? 'bg-primary/[0.07] hover:bg-primary/[0.11]' : ''}`}>
        <span className="relative z-10 flex h-7 items-center justify-center">
          <StationMark level={topic.mastery} color={color} size={depth ? 15 : 19} />
        </span>
        <span className="min-w-0" style={{ paddingLeft: depth * 18 }}>
          {detail ? (
            <button
              type="button"
              aria-expanded={open}
              aria-controls={detailId}
              onClick={() => setOpen((o) => !o)}
              className="-ml-1 rounded-sm px-1 py-0.5 text-left transition-colors duration-150 hover:bg-surface-2"
            >
              <span className={titleClass}>{topic.title}</span>
              <ChevronRight
                size={14}
                aria-hidden
                className={`ml-1 inline-block align-[-2px] text-ink-subtle transition-transform duration-150 ${open ? 'rotate-90' : ''}`}
              />
            </button>
          ) : (
            <span className={`${titleClass} block py-0.5`}>{topic.title}</span>
          )}
          {inFocus && <FocusTag focus={inFocus} />}
          {rounds > 1 && (
            <span className="ml-1 text-caption text-ink-subtle" title={`Finished in ${rounds} focuses`}>
              {rounds} rounds
            </span>
          )}
          <span className="mt-1 flex items-center gap-2 md:hidden">
            <MasteryChip level={topic.mastery} color={color} />
            <span className="numerals text-body-sm text-ink-subtle">{hours(topic.est_hours)}</span>
          </span>
          <TooBig topic={topic} onSplit={() => setForm('split')} />
          {showSources && <TopicSources sources={topic.sources} />}
          {(topic.mastery > 0 || (topic.items?.concepts_done ?? 0) + (topic.items?.outcomes_done ?? 0) > 0) && (
            <ItemProgress topic={topic} />
          )}
          {open && <TopicDetail topic={topic} id={detailId} trackable={trackable} />}
        </span>
        {/* Fixed slots, so the icons line up down the whole roadmap. */}
        <span className="-mt-0.5 flex justify-end gap-0.5">
          {focusable ? (
            <FocusPickButton
              goalId={goalId}
              pick={{ kind: 'topic', id: topic.id }}
              title={topic.title}
              compact
              inFocus={topic.focus}
            />
          ) : (
            <span className="size-7" aria-hidden />
          )}
          {inToday ? (
            <AddToToday goalId={goalId} topicId={topic.id} inPlan={inToday.has(topic.id)} compact title={topic.title} />
          ) : (
            <span className="size-7" aria-hidden />
          )}
          {topic.has_note ? (
            <Link
              to={`/notes?topic=${topic.id}`}
              className="grid size-7 shrink-0 place-items-center rounded-sm text-ink-subtle transition-colors duration-150 hover:bg-surface-2 hover:text-ink"
              aria-label={`Open notes for ${topic.title}`}
              title="Open notes"
            >
              <FileText size={14} aria-hidden />
            </Link>
          ) : (
            <span className="size-7" aria-hidden />
          )}
        </span>
        <span className="hidden justify-end md:flex">
          <MasteryChip level={topic.mastery} color={color} />
        </span>
        <span className="hidden pt-0.5 text-right numerals text-body-sm text-ink-subtle md:block">
          {hours(topic.est_hours)}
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
              <Button variant="quiet" onClick={() => setForm('split')}>
                <Scissors size={14} aria-hidden /> Split
              </Button>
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
          {form === 'split' && <SplitForm topic={topic} onDone={() => close()} onCancel={() => close()} />}
        </div>
      )}
    </li>
  )
}

/** Marks a topic waiting in a focus, so the learner's current picks stand out on the map. */
function FocusTag({ focus }: { focus: NonNullable<TopicNode['focus']> }) {
  const proposed = focus.status === 'proposed'
  return (
    <Link
      to="/"
      title={`${proposed ? 'Suggested focus' : 'Focus'} “${focus.title}”: open Now`}
      className={`ml-1.5 inline-flex h-5 items-center gap-1 rounded-full px-2 align-[1px] text-caption font-semibold text-primary-hover transition-colors duration-150 ${
        proposed ? 'border border-dashed border-primary-hover/60 hover:bg-primary/10' : 'bg-primary/12 hover:bg-primary/20'
      }`}
    >
      <Crosshair size={11} strokeWidth={2.6} aria-hidden />
      {proposed ? 'Suggested' : 'In focus'}
    </Link>
  )
}
