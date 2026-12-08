import type { TopicNode } from '../lib/api'
import { RichText } from './RichText'

/** What to understand, what you can do when done, and how to get there. */
export function TopicDetail({ topic, id }: { topic: TopicNode; id: string }) {
  const concepts = topic.concepts ?? []
  const outcomes = topic.outcomes ?? []
  return (
    <div id={id} className="mt-2 mb-2 max-w-[68ch] space-y-4 rounded-md bg-surface-2/70 p-4 text-body-sm">
      {topic.description && <RichText text={topic.description} className="text-body text-ink-muted" />}
      {concepts.length > 0 && (
        <section>
          <h3 className="font-display text-body-sm font-bold text-ink">Concepts to understand</h3>
          <ul className="mt-2 flex flex-wrap gap-1.5" aria-label="Concepts to understand">
            {concepts.map((c) => (
              <li key={c} className="rounded-full border border-hairline-strong bg-surface-1 px-2.5 py-0.5 text-ink-muted">
                <RichText text={c} inline />
              </li>
            ))}
          </ul>
        </section>
      )}
      {outcomes.length > 0 && (
        <section>
          <h3 className="font-display text-body-sm font-bold text-ink">When you're done, you can</h3>
          <ul className="mt-2 list-disc space-y-1 pl-5 text-ink-muted marker:text-ink-subtle">
            {outcomes.map((o) => (
              <li key={o}>
                <RichText text={o} inline />
              </li>
            ))}
          </ul>
        </section>
      )}
      {topic.approach && (
        <section>
          <h3 className="font-display text-body-sm font-bold text-ink">How to proceed</h3>
          <RichText text={topic.approach} className="mt-2 text-ink-muted" />
        </section>
      )}
    </div>
  )
}
