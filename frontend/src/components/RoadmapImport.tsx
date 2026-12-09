import { useMutation } from '@tanstack/react-query'
import { FileUp, Upload } from 'lucide-react'
import { useId, useState } from 'react'
import { api, type RoadmapReport } from '../lib/api'
import { hours } from '../lib/format'
import { useWrite } from '../lib/useWrite'
import { Button, FormError } from './Form'

const EXAMPLE = `{
  "title": "Python for backend",
  "modules": [{
    "title": "Python for backend",
    "description": "The language, the way a backend uses it.",
    "milestone": "Ship a small typed service",
    "sections": [{
      "title": "Learn OOP",
      "topics": [
        {"title": "Python classes", "est_hours": 1},
        {"title": "Constructors", "est_hours": 0.5}
      ]
    }]
  }]
}`

/**
 * Paste or upload a roadmap as JSON (what an agent writes for draft_roadmap). The server checks it
 * first and lists every problem with its place; a clean one becomes a draft to approve.
 */
export function RoadmapImport({ onDone, onCancel }: { onDone: (goalId: number) => void; onCancel: () => void }) {
  const [text, setText] = useState('')
  const [parseError, setParseError] = useState<string | null>(null)
  const [report, setReport] = useState<RoadmapReport | null>(null)
  const textId = useId()
  const fileId = useId()
  const parse = (): unknown => {
    try {
      setParseError(null)
      return JSON.parse(text)
    } catch (e) {
      setParseError(`That is not valid JSON: ${(e as Error).message}`)
      setReport(null)
      return undefined
    }
  }
  // Checking writes nothing, so nothing needs refreshing.
  const check = useMutation({ mutationFn: (doc: unknown) => api.checkRoadmap(doc), onSuccess: setReport })
  const save = useWrite((doc: unknown) => api.importRoadmap(doc), (r) => onDone(r.id))
  const run = (fn: (doc: unknown) => void) => {
    const doc = parse()
    if (doc !== undefined) fn(doc)
  }
  return (
    <section
      aria-labelledby={`${textId}-h`}
      className="my-2 max-w-[880px] space-y-4 rounded-lg border border-hairline-strong bg-surface-1 p-5"
      onKeyDown={(e) => e.key === 'Escape' && onCancel()}
    >
      <div>
        <h3 id={`${textId}-h`} className="font-display text-heading text-ink">
          Import a roadmap
        </h3>
        <p className="mt-1 max-w-[68ch] text-body-sm text-ink-muted">
          Paste the JSON an agent wrote, or upload a <code>.json</code> file. Modules hold sections, sections hold
          topics (and subsections one level deep), and every topic is at most two hours. It is checked before anything
          is saved, and saved as a draft you approve.
        </p>
      </div>
      <div>
        <label htmlFor={textId} className="block text-body-sm font-medium text-ink">
          Roadmap JSON
        </label>
        <textarea
          id={textId}
          rows={12}
          value={text}
          spellCheck={false}
          placeholder={EXAMPLE}
          onChange={(e) => {
            setText(e.target.value)
            setReport(null)
          }}
          className="mt-1.5 w-full rounded-md border border-hairline-strong bg-surface-1 px-3 py-2 font-mono text-body-sm text-ink placeholder:text-ink-subtle hover:border-ink-subtle focus:border-primary"
        />
        <label
          htmlFor={fileId}
          className="mt-2 inline-flex h-8 cursor-pointer items-center gap-1.5 rounded-sm px-2 text-body-sm text-ink-subtle transition-colors duration-150 hover:bg-surface-2 hover:text-ink"
        >
          <FileUp size={14} aria-hidden /> Upload a .json file
        </label>
        <input
          id={fileId}
          type="file"
          accept="application/json,.json"
          className="sr-only"
          onChange={(e) => {
            const file = e.target.files?.[0]
            if (file)
              void file.text().then((t) => {
                setText(t)
                setReport(null)
              })
          }}
        />
      </div>
      {parseError && (
        <p role="alert" className="text-body-sm text-danger">
          {parseError}
        </p>
      )}
      {report && <Report report={report} />}
      <FormError error={check.error ?? save.error} />
      <div className="flex flex-wrap gap-2">
        <Button disabled={!text.trim() || check.isPending} onClick={() => run((doc) => check.mutate(doc))}>
          {check.isPending ? 'Checking…' : 'Check it'}
        </Button>
        <Button
          variant="primary"
          disabled={!report?.ok || save.isPending}
          onClick={() => run((doc) => save.mutate(doc))}
        >
          <Upload size={14} aria-hidden /> {save.isPending ? 'Importing…' : 'Import as a draft'}
        </Button>
        <Button variant="quiet" onClick={onCancel}>
          Cancel
        </Button>
      </div>
    </section>
  )
}

function Report({ report }: { report: RoadmapReport }) {
  const counts = `${report.modules} ${report.modules === 1 ? 'module' : 'modules'}, ${report.sections} ${
    report.sections === 1 ? 'section' : 'sections'
  }, ${report.topics} ${report.topics === 1 ? 'topic' : 'topics'} (${hours(report.hours)})`
  if (!report.ok)
    return (
      <div role="alert" className="rounded-md border border-danger/40 p-3">
        <p className="text-body-sm font-semibold text-danger">
          Fix {report.errors.length === 1 ? 'this' : `these ${report.errors.length}`} before importing:
        </p>
        <ul className="mt-1.5 list-disc space-y-1 pl-5 text-body-sm text-ink-muted marker:text-ink-subtle">
          {report.errors.slice(0, 20).map((e) => (
            <li key={e} className="wrap-anywhere">
              {e}
            </li>
          ))}
          {report.errors.length > 20 && <li>and {report.errors.length - 20} more</li>}
        </ul>
      </div>
    )
  return (
    <div role="status" className="rounded-md bg-surface-2/70 p-3 text-body-sm">
      <p className="text-ink">Ready: {counts}.</p>
      {report.gaps.length > 0 && (
        <details className="mt-1.5 text-ink-muted">
          <summary className="cursor-pointer text-ink-subtle hover:text-ink">
            {report.gaps.length} {report.gaps.length === 1 ? 'topic is' : 'topics are'} thin (you can still import)
          </summary>
          <ul className="mt-1.5 list-disc space-y-1 pl-5 marker:text-ink-subtle">
            {report.gaps.slice(0, 20).map((g) => (
              <li key={g} className="wrap-anywhere">
                {g}
              </li>
            ))}
          </ul>
        </details>
      )}
    </div>
  )
}
