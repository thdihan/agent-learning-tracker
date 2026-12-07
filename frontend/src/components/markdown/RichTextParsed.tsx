import ReactMarkdown, { type Components } from 'react-markdown'
import remarkGfm from 'remark-gfm'
import { cleanText } from '../../lib/text'

const block: Components = {
  a: ({ href, children }) =>
    href && /^https?:\/\//.test(href) ? (
      <a href={href} target="_blank" rel="noreferrer">
        {children}
      </a>
    ) : (
      <>{children}</>
    ),
  // No images from agent text: show the alt text or address as a plain link instead.
  img: ({ src, alt }) =>
    typeof src === 'string' && /^https?:\/\//.test(src) ? (
      <a href={src} target="_blank" rel="noreferrer">
        {alt || src}
      </a>
    ) : null,
  pre: ({ children }) => <pre className="rich-pre">{children}</pre>,
}

/** In a chip or list item, paragraphs would add block spacing: render them inline. */
const inlineOnly: Components = { ...block, p: ({ children }) => <>{children}</> }

/**
 * Markdown that agents write in roadmap and plan text: a standard CommonMark + GFM parser, so
 * nested emphasis, lists, tables and code render correctly. Raw HTML is never rendered.
 */
export default function RichTextParsed({ text, inline = false, className = '' }: { text: string; inline?: boolean; className?: string }) {
  const Tag = inline ? 'span' : 'div'
  return (
    <Tag className={`rich-text ${className}`}>
      <ReactMarkdown remarkPlugins={[remarkGfm]} components={inline ? inlineOnly : block}>
        {cleanText(text)}
      </ReactMarkdown>
    </Tag>
  )
}
