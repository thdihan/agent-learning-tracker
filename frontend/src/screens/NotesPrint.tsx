import { useQuery } from '@tanstack/react-query'
import { useEffect, useState } from 'react'
import { useSearchParams } from 'react-router-dom'
import { Markdown } from '../components/markdown/Markdown'
import { api } from '../lib/api'
import { stripTitle } from '../lib/format'

/**
 * The PDF export: every sheet of a goal on light paper, then the browser's print dialog
 * ("Save as PDF"). Diagrams and highlighting load first, so the dialog opens on a finished page.
 */
export function NotesPrintScreen() {
  const [params] = useSearchParams()
  const goalId = Number(params.get('goal'))
  const bundle = useQuery({ queryKey: ['notes-print', goalId], queryFn: () => api.notesPrint(goalId), enabled: goalId > 0 })
  const [printed, setPrinted] = useState(false)
  const [today] = useState(() => new Date().toLocaleDateString(undefined, { dateStyle: 'long' }))

  useEffect(() => {
    document.documentElement.classList.add('paper')
    return () => document.documentElement.classList.remove('paper')
  }, [])

  useEffect(() => {
    if (!bundle.data || printed || params.has('noprint')) return
    document.title = `${bundle.data.title} — notes`
    const settle = async () => {
      await document.fonts.ready
      // wait until diagrams and highlighted code have rendered (or give up after 8 s)
      const start = Date.now()
      while (Date.now() - start < 8000 && document.querySelector('.paper-sheet .skeleton, .paper-sheet pre:not(.shiki)')) {
        await new Promise((r) => setTimeout(r, 150))
      }
      await Promise.all(
        Array.from(document.images, (img) => (img.complete ? null : new Promise((r) => img.addEventListener('load', r, { once: true })))),
      )
      setPrinted(true)
      window.print()
    }
    void settle()
  }, [bundle.data, printed, params])

  if (!goalId) return <p className="p-10">Open this page from the Notes screen.</p>
  if (bundle.isPending) return <p className="p-10 text-ink-subtle">Preparing your notes…</p>
  if (bundle.isError) return <p className="p-10">Could not load the notes: {bundle.error.message}</p>

  const { title, description, sheets } = bundle.data
  return (
    <div className="paper-doc mx-auto max-w-[760px] px-10 py-12">
      <header className="paper-cover">
        <p className="text-caption uppercase tracking-[0.08em] text-ink-subtle">Notes</p>
        <h1 className="mt-2 text-display text-ink">{title}</h1>
        {description && <p className="mt-3 max-w-[60ch] text-body text-ink-muted">{description}</p>}
        <p className="mt-6 text-caption text-ink-subtle">
          {sheets.length} {sheets.length === 1 ? 'sheet' : 'sheets'} · {today}
        </p>
        <button type="button" onClick={() => window.print()} className="no-print mt-6 h-8 rounded-md border border-hairline px-3 text-body-sm">
          Print or save as PDF
        </button>
      </header>
      {sheets.map((sh, i) => {
        const newModule = i === 0 || sh.module !== sheets[i - 1].module
        return (
          <section key={sh.topic_id} className="paper-sheet">
            {newModule && <p className="paper-module">{sh.module}</p>}
            <h2 className={sh.subtopic ? 'text-heading text-ink' : 'text-title text-ink'}>{sh.title}</h2>
            <div className="prose-note mt-4">
              <Markdown markdown={stripTitle(sh.markdown, sh.title)} dir={sh.dir} theme="light" />
            </div>
          </section>
        )
      })}
    </div>
  )
}
