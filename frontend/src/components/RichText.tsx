import { lazy, Suspense } from 'react'
import { cleanText } from '../lib/text'

// The Markdown parser loads on first use, so it stays out of the main bundle.
const Parsed = lazy(() => import('./markdown/RichTextParsed'))

interface Props {
  text: string
  inline?: boolean
  className?: string
}

/** Agent-written Markdown (CommonMark + GFM, never raw HTML), with plain text while the parser loads. */
export function RichText(props: Props) {
  const Tag = props.inline ? 'span' : 'div'
  return (
    <Suspense fallback={<Tag className={`whitespace-pre-line ${props.className ?? ''}`}>{cleanText(props.text)}</Tag>}>
      <Parsed {...props} />
    </Suspense>
  )
}
