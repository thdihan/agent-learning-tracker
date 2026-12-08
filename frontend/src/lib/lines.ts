import type { GoalTree, TopicNode } from './api'

/** Each module is a line on the map; colours repeat after six. */
export const LINE_COUNT = 6

export function lineColor(index: number | null | undefined): string {
  if (index == null || index < 0) return 'var(--color-line-none)'
  return `var(--color-line-${(index % LINE_COUNT) + 1})`
}

/** topic id -> index of the module it belongs to, including subtopics. */
export function topicLines(tree: GoalTree | undefined): Map<number, number> {
  const map = new Map<number, number>()
  const walk = (t: TopicNode, i: number) => {
    map.set(t.id, i)
    t.subtopics.forEach((s) => walk(s, i))
  }
  tree?.modules.forEach((m, i) => m.topics.forEach((t) => walk(t, i)))
  return map
}

/** Topics that carry hours themselves (no subtopics). */
export function leafTopics(topics: TopicNode[]): TopicNode[] {
  return topics.flatMap((t) => (t.subtopics.length ? leafTopics(t.subtopics) : [t]))
}
