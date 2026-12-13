import { Check } from 'lucide-react'
import { api, type ItemKind, type TopicNode } from '../lib/api'
import { useWrite } from '../lib/useWrite'
import { FormError } from './Form'
import { RichText } from './RichText'

/** "4 of 6 concepts · 0 of 2 outcomes": what is done inside a topic, under its title. */
export function ItemProgress({ topic }: { topic: TopicNode }) {
  const items = topic.items
  if (!items || items.concepts + items.outcomes === 0) return null
  const count = (done: number, total: number, word: string) => `${done} of ${total} ${word}${total === 1 ? '' : 's'}`
  const parts = [
    items.concepts > 0 && count(items.concepts_done, items.concepts, 'concept'),
    items.outcomes > 0 && count(items.outcomes_done, items.outcomes, 'outcome'),
  ].filter((x): x is string => Boolean(x))
  return (
    <span className="flex flex-wrap gap-x-2 text-caption text-ink-subtle">
      {parts.map((p, i) => (
        <span key={p}>
          {i > 0 && <span aria-hidden className="mr-2">·</span>}
          {p}
        </span>
      ))}
    </span>
  )
}

/** What to understand, what you can do when done, and how to get there. On an active roadmap
 * each concept and outcome can be ticked off by hand; logs tick them too. */
export function TopicDetail({ topic, id, trackable = false }: { topic: TopicNode; id: string; trackable?: boolean }) {
  const concepts = topic.concepts ?? []
  const outcomes = topic.outcomes ?? []
  const conceptsDone = new Set(topic.concepts_done ?? [])
  const outcomesDone = new Set(topic.outcomes_done ?? [])
  const mark = useWrite((x: { kind: ItemKind; item: string; done: boolean }) =>
    api.markTopicItem(topic.id, x.kind, x.item, x.done),
  )
  const toggle = (kind: ItemKind, item: string, done: boolean) => {
    if (trackable && !mark.isPending) mark.mutate({ kind, item, done: !done })
  }
  return (
    <div id={id} className="mt-2 mb-2 max-w-[68ch] space-y-4 rounded-md bg-surface-2/70 p-4 text-body-sm">
      {topic.description && <RichText text={topic.description} className="text-body text-ink-muted" />}
      {trackable && topic.revision && <RevisionLine revision={topic.revision} />}
      {concepts.length > 0 && (
        <section>
          <h3 className="font-display text-body-sm font-bold text-ink">
            Concepts to understand
            {trackable && (
              <span className="ml-2 font-sans font-normal text-ink-subtle numerals">
                {conceptsDone.size} of {concepts.length} covered
              </span>
            )}
          </h3>
          <ul className="mt-2 flex flex-wrap gap-1.5" aria-label="Concepts to understand">
            {concepts.map((c) => {
              const done = conceptsDone.has(c)
              const chip = `inline-flex items-center gap-1 rounded-full border px-2.5 py-0.5 ${
                done ? 'border-ink-subtle bg-surface-1 text-ink' : 'border-hairline-strong bg-surface-1 text-ink-muted'
              }`
              return (
                <li key={c}>
                  {trackable ? (
                    <button
                      type="button"
                      aria-pressed={done}
                      disabled={mark.isPending}
                      onClick={() => toggle('concept', c, done)}
                      title={done ? 'Covered. Click to mark it open again.' : 'Click when you have covered it.'}
                      className={`${chip} transition-colors duration-150 hover:bg-surface-2 disabled:opacity-60`}
                    >
                      {done && <Check size={12} aria-hidden className="shrink-0" />}
                      <RichText text={c} inline />
                      <span className="sr-only">{done ? ' (covered)' : ' (open)'}</span>
                    </button>
                  ) : (
                    <span className={chip}>
                      <RichText text={c} inline />
                    </span>
                  )}
                </li>
              )
            })}
          </ul>
        </section>
      )}
      {outcomes.length > 0 && (
        <section>
          <h3 className="font-display text-body-sm font-bold text-ink">
            When you're done, you can
            {trackable && (
              <span className="ml-2 font-sans font-normal text-ink-subtle numerals">
                {outcomesDone.size} of {outcomes.length} met
              </span>
            )}
          </h3>
          {trackable ? (
            <ul className="mt-2 space-y-1" aria-label="Outcomes">
              {outcomes.map((o) => {
                const done = outcomesDone.has(o)
                return (
                  <li key={o}>
                    <button
                      type="button"
                      role="checkbox"
                      aria-checked={done}
                      disabled={mark.isPending}
                      onClick={() => toggle('outcome', o, done)}
                      className="-mx-1 flex w-full items-start gap-2 rounded-sm px-1 py-0.5 text-left transition-colors duration-150 hover:bg-surface-1 disabled:opacity-60"
                    >
                      <span
                        aria-hidden
                        className={`mt-[3px] grid size-4 shrink-0 place-items-center rounded-[4px] border ${
                          done ? 'border-ink bg-ink text-surface-1' : 'border-ink-subtle'
                        }`}
                      >
                        {done && <Check size={12} strokeWidth={3} />}
                      </span>
                      <span className={done ? 'text-ink' : 'text-ink-muted'}>
                        <RichText text={o} inline />
                      </span>
                    </button>
                  </li>
                )
              })}
            </ul>
          ) : (
            <ul className="mt-2 list-disc space-y-1 pl-5 text-ink-muted marker:text-ink-subtle">
              {outcomes.map((o) => (
                <li key={o}>
                  <RichText text={o} inline />
                </li>
              ))}
            </ul>
          )}
        </section>
      )}
      {mark.error && <FormError error={mark.error} />}
      {topic.approach && (
        <section>
          <h3 className="font-display text-body-sm font-bold text-ink">How to proceed</h3>
          <RichText text={topic.approach} className="mt-2 text-ink-muted" />
        </section>
      )}
    </div>
  )
}

function RevisionLine({ revision: r }: { revision: NonNullable<TopicNode['revision']> }) {
  const day = new Date(`${r.due}T00:00:00Z`).toLocaleDateString(undefined, { month: 'short', day: 'numeric', timeZone: 'UTC' })
  const text = !r.is_due
    ? `Next revision ${day}`
    : r.overdue_days === 0
      ? 'Due for revision today'
      : `Due for revision since ${day}`
  return (
    <p className="text-caption text-ink-subtle">
      <span className={r.is_due ? 'font-semibold text-ink-muted' : ''}>{text}</span> · step {r.step} of {r.steps}
      {r.last_revised ? ' · revised before' : ''}
    </p>
  )
}
