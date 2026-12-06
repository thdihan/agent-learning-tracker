import type { TopicNode } from './api'

/** Whether a topic has anything to show when opened: description, concepts, outcomes or approach. */
export const hasDetail = (t: TopicNode): boolean =>
  Boolean(t.description || t.concepts?.length || t.outcomes?.length || t.approach)
