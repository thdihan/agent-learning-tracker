import { useEffect, useState } from 'react'

/** Highlighted code. Shiki and each grammar load on first use, so they stay out of the main bundle. */
export function CodeBlock({ code, lang, theme }: { code: string; lang: string; theme: 'dark' | 'light' }) {
  const [html, setHtml] = useState<string | null>(null)
  useEffect(() => {
    let alive = true
    import('shiki')
      .then(async ({ codeToHtml, bundledLanguages }) => {
        const language = lang in bundledLanguages ? lang : 'text'
        const out = await codeToHtml(code, {
          lang: language,
          theme: theme === 'dark' ? 'github-dark-default' : 'github-light-default',
        })
        if (alive) setHtml(out)
      })
      .catch(() => alive && setHtml(null))
    return () => {
      alive = false
    }
  }, [code, lang, theme])

  return (
    <figure className="code-block">
      {lang && lang !== 'text' && <figcaption>{lang}</figcaption>}
      {html ? (
        // Shiki escapes the code it highlights.
        <div dangerouslySetInnerHTML={{ __html: html }} />
      ) : (
        <pre>
          <code>{code}</code>
        </pre>
      )}
    </figure>
  )
}
