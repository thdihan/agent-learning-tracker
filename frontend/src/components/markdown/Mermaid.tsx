import { useEffect, useId, useState } from 'react'

let ready: Promise<typeof import('mermaid').default> | null = null
let currentTheme: 'dark' | 'light' | null = null

function load(theme: 'dark' | 'light') {
  if (!ready || currentTheme !== theme) {
    currentTheme = theme
    ready = import('mermaid').then(({ default: mermaid }) => {
      mermaid.initialize({
        startOnLoad: false,
        securityLevel: 'strict', // sanitizes labels and disables click handlers
        theme: theme === 'dark' ? 'dark' : 'neutral',
        fontFamily: 'Inter Variable, Inter, system-ui, sans-serif',
        themeVariables:
          theme === 'dark'
            ? { background: '#0f1011', primaryColor: '#191a1b', primaryBorderColor: '#5e6ad2', lineColor: '#8a8f98', primaryTextColor: '#f7f8f8', edgeLabelBackground: '#0f1011', tertiaryColor: '#141516' }
            : { edgeLabelBackground: '#f6f7f8' },
      })
      return mermaid
    })
  }
  return ready
}

/** A ```mermaid block drawn as SVG; mermaid loads only when a sheet contains one. */
export function Mermaid({ code, theme }: { code: string; theme: 'dark' | 'light' }) {
  const id = `mmd-${useId().replace(/[^a-zA-Z0-9]/g, '')}`
  const [svg, setSvg] = useState<string | null>(null)
  const [failed, setFailed] = useState(false)
  useEffect(() => {
    let alive = true
    load(theme)
      .then((mermaid) => mermaid.render(id, code))
      .then(({ svg }) => alive && setSvg(svg))
      .catch(() => alive && setFailed(true))
    return () => {
      alive = false
    }
  }, [code, id, theme])

  if (failed)
    return (
      <figure className="code-block">
        <figcaption>mermaid · could not be drawn</figcaption>
        <pre>
          <code>{code}</code>
        </pre>
      </figure>
    )
  if (!svg) return <div className="skeleton my-4 h-40" aria-label="Drawing diagram" />
  // Rendered with securityLevel 'strict' (DOMPurify-sanitized by mermaid).
  return <figure className="diagram" role="img" dangerouslySetInnerHTML={{ __html: svg }} />
}
