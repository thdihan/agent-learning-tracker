import 'katex/dist/katex.min.css'
import ReactMarkdown, { type Components } from 'react-markdown'
import rehypeKatex from 'rehype-katex'
import remarkGfm from 'remark-gfm'
import remarkMath from 'remark-math'
import { noteAssetUrl } from '../../lib/api'
import { CodeBlock } from './CodeBlock'
import { Mermaid } from './Mermaid'

/**
 * Renders a note sheet. Raw HTML is never rendered (react-markdown's default); diagrams arrive as
 * sanitized SVG files shown through <img>, or as mermaid blocks. Only the sheet's own diagram files
 * load as images: other image links are shown as links, so a note cannot make the browser call out.
 */
export function Markdown({ markdown, dir, theme = 'dark' }: { markdown: string; dir: string; theme?: 'dark' | 'light' }) {
  const components: Components = {
    pre: ({ children }) => <>{children}</>,
    code: ({ className, children }) => {
      const lang = /language-([\w+#-]+)/.exec(className ?? '')?.[1]
      const text = String(children ?? '')
      if (!lang && !text.includes('\n')) return <code className="inline-code">{children}</code>
      const code = text.replace(/\n$/, '')
      if (lang === 'mermaid') return <Mermaid code={code} theme={theme} />
      return <CodeBlock code={code} lang={lang ?? 'text'} theme={theme} />
    },
    img: ({ src, alt }) => {
      const url = typeof src === 'string' ? noteAssetUrl(dir, src) : null
      if (!url) return typeof src === 'string' ? <a href={src}>{alt || src}</a> : null
      return (
        <figure className="diagram">
          <img src={url} alt={alt ?? ''} loading="lazy" />
          {alt && alt !== 'Diagram' && <figcaption>{alt}</figcaption>}
        </figure>
      )
    },
    a: ({ href, children }) => {
      const external = !!href && /^https?:\/\//.test(href)
      return (
        <a href={href} {...(external ? { target: '_blank', rel: 'noreferrer' } : {})}>
          {children}
        </a>
      )
    },
    table: ({ children }) => (
      <div className="table-wrap">
        <table>{children}</table>
      </div>
    ),
  }
  return (
    <ReactMarkdown remarkPlugins={[remarkGfm, remarkMath]} rehypePlugins={[rehypeKatex]} components={components}>
      {markdown}
    </ReactMarkdown>
  )
}
