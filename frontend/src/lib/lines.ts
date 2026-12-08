import type { GoalTree, TopicNode } from './api'

/** Each module is a line on the map; colours repeat after six. */
export const LINE_COUNT = 6

export function lineColor(index: number | null | undefined): string {
  if (index == null || index < 0) return 'var(--color-line-none)'
  return `var(--color-line-${(index % LINE_COUNT) + 1})`
}

/** topic id -> index of the module it belongs to, including those in sections. */
export function topicLines(tree: GoalTree | undefined): Map<number, number> {
  const map = new Map<number, number>()
  const walk = (t: TopicNode, i: number) => {
    map.set(t.id, i)
    t.children.forEach((s) => walk(s, i))
  }
  tree?.modules.forEach((m, i) => m.topics.forEach((t) => walk(t, i)))
  return map
}

/** The atomic topics under some nodes (sections only group them). */
export function leafTopics(topics: TopicNode[]): TopicNode[] {
  return topics.flatMap((t) => (t.kind === 'section' ? leafTopics(t.children) : [t]))
}

/** Every atomic topic under some nodes, with the section titles above it (outermost first). */
export function leafPaths(topics: TopicNode[], above: string[] = []): { topic: TopicNode; sections: string[] }[] {
  return topics.flatMap((t) =>
    t.kind === 'section' ? leafPaths(t.children, [...above, t.title]) : [{ topic: t, sections: above }],
  )
}

/** Every node (sections and topics), depth first. */
export function allNodes(topics: TopicNode[]): TopicNode[] {
  return topics.flatMap((t) => [t, ...allNodes(t.children)])
}
