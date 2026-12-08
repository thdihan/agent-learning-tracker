const CODE_SPAN = /(```[\s\S]*?```|`[^`\n]*`)/
const ESCAPED = /\\r\\n|\\n|\\t/g

/**
 * Undo double escaping in text that has no real line breaks (the server does the same when it
 * saves): agents sometimes send a newline as the two characters backslash and n. Code spans are
 * left alone, so a deliberate "\n" inside `code` survives.
 */
export function cleanText(value: string): string {
  if (value.trim().includes('\n') || !/\\[nt]/.test(value)) return value
  return value
    .split(CODE_SPAN)
    .map((part, i) => (i % 2 ? part : part.replace(ESCAPED, (m) => (m === '\\t' ? '\t' : '\n'))))
    .join('')
}

/** A one-line preview of Markdown: markers removed, line breaks folded into spaces. */
export function plainText(markdown: string): string {
  return cleanText(markdown)
    .replace(/!?\[([^\]]*)\]\([^)]*\)/g, '$1')
    .replace(/[*_`#>]+/g, '')
    .replace(/\s+/g, ' ')
    .trim()
}

/** Drop empty rows from list fields before saving. */
export const cleanList = (items: string[]) => items.map((x) => x.trim()).filter(Boolean)
