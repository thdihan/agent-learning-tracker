import { ImagePlus } from 'lucide-react'
import { useId, useRef, useState } from 'react'
import { api } from '../lib/api'
import { useColorScheme } from '../lib/hooks'
import { useWrite } from '../lib/useWrite'
import { Button, FormError } from './Form'
import { Markdown } from './markdown/Markdown'

/** Name a diagram file after the uploaded file: "Bridge network.svg" → "bridge-network". */
const slug = (name: string) =>
  name
    .replace(/\.svg$/i, '')
    .toLowerCase()
    .replace(/[^a-z0-9]+/g, '-')
    .replace(/^-+|-+$/g, '')
    .slice(0, 40) || 'diagram'

/**
 * The learner writes a topic's sheet in Markdown, with a preview rendered exactly as the reader
 * shows it. Saving commits to the notes git repo; an SVG goes through the same sanitizer as an agent's.
 */
export function NoteEditor({
  topicId,
  initial,
  dir,
  onDone,
}: {
  topicId: number
  initial: string
  dir: string
  onDone: () => void
}) {
  const [markdown, setMarkdown] = useState(initial)
  const [preview, setPreview] = useState(false)
  const area = useRef<HTMLTextAreaElement>(null)
  const fileId = useId()
  const scheme = useColorScheme()
  const save = useWrite(() => api.writeNote(topicId, markdown), onDone)
  const diagram = useWrite(async (file: File) => api.saveDiagram(topicId, slug(file.name), await file.text()), (r) => {
    // Put the image line where the cursor is.
    const el = area.current
    const at = el?.selectionStart ?? markdown.length
    const line = `\n${r.markdown}\n`
    setMarkdown(markdown.slice(0, at) + line + markdown.slice(at))
  })
  const dirty = markdown !== initial

  return (
    <form
      className="min-w-0 space-y-3 pb-10"
      onSubmit={(e) => {
        e.preventDefault()
        save.mutate(undefined)
      }}
    >
      <div className="flex flex-wrap items-center justify-between gap-2">
        <div role="tablist" aria-label="Editor view" className="flex gap-1">
          {(['Write', 'Preview'] as const).map((label) => {
            const on = (label === 'Preview') === preview
            return (
              <button
                key={label}
                type="button"
                role="tab"
                aria-selected={on}
                onClick={() => setPreview(label === 'Preview')}
                className={`h-8 rounded-full border px-3 text-body-sm transition-colors duration-150 ${
                  on ? 'border-ink bg-surface-2 font-medium text-ink' : 'border-hairline-strong text-ink-subtle hover:text-ink'
                }`}
              >
                {label}
              </button>
            )
          })}
        </div>
        <label
          htmlFor={fileId}
          className="inline-flex h-8 cursor-pointer items-center gap-1.5 rounded-sm px-2 text-body-sm text-ink-subtle transition-colors duration-150 hover:bg-surface-2 hover:text-ink has-focus-visible:outline-2 has-focus-visible:outline-primary"
        >
          <ImagePlus size={14} aria-hidden /> {diagram.isPending ? 'Adding…' : 'Add SVG diagram'}
          <input
            id={fileId}
            type="file"
            accept=".svg,image/svg+xml"
            className="sr-only"
            onChange={(e) => {
              const file = e.target.files?.[0]
              if (file) diagram.mutate(file)
              e.target.value = ''
            }}
          />
        </label>
      </div>
      <FormError error={diagram.error} />
      {preview ? (
        <div className="prose-note min-h-[320px] rounded-md border border-hairline bg-surface-1 p-5">
          <Markdown markdown={markdown} dir={dir} theme={scheme} />
        </div>
      ) : (
        <textarea
          ref={area}
          value={markdown}
          onChange={(e) => setMarkdown(e.target.value)}
          aria-label="Note sheet in Markdown"
          spellCheck
          rows={22}
          className="block w-full rounded-md border border-hairline-strong bg-surface-1 px-4 py-3 font-mono text-body-sm leading-relaxed text-ink hover:border-ink-subtle focus:border-primary"
        />
      )}
      <p className="text-caption text-ink-subtle">
        Markdown with code blocks, ```mermaid diagrams and $math$. Saving commits a new version to your notes repo.
      </p>
      <FormError error={save.error} />
      <div className="flex flex-wrap gap-2">
        <Button type="submit" variant="primary" disabled={save.isPending || !markdown.trim()}>
          {save.isPending ? 'Saving…' : 'Save sheet'}
        </Button>
        <Button variant="quiet" className="h-9" onClick={onDone}>
          {dirty ? 'Discard changes' : 'Cancel'}
        </Button>
      </div>
    </form>
  )
}
