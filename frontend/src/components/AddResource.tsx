import { useQuery } from '@tanstack/react-query'
import { Plus, Unlink } from 'lucide-react'
import { type FormEvent, type ReactNode, useId, useState } from 'react'
import { api } from '../lib/api'
import { useWrite } from '../lib/useWrite'
import { Button, Field, FormError, IconButton, TextArea, TextInput } from './Form'

/** The learner adds what they learn from: a link, a file, pasted text, or one already in the library. */

type Tab = 'link' | 'file' | 'text' | 'library'
const TABS: { value: Tab; label: string }[] = [
  { value: 'link', label: 'Link' },
  { value: 'file', label: 'File' },
  { value: 'text', label: 'Paste text' },
  { value: 'library', label: 'From library' },
]

function Submit({ pending, label, error }: { pending: boolean; label: string; error: Error | null }) {
  return (
    <>
      <FormError error={error} />
      <Button type="submit" variant="primary" disabled={pending}>
        {pending ? 'Reading…' : label}
      </Button>
    </>
  )
}

function Frame({ onSubmit, children }: { onSubmit: () => void; children: ReactNode }) {
  return (
    <form
      className="space-y-4"
      onSubmit={(e: FormEvent) => {
        e.preventDefault()
        onSubmit()
      }}
    >
      {children}
    </form>
  )
}

function LinkForm({ goalId, onDone }: { goalId: number; onDone: () => void }) {
  const [url, setUrl] = useState('')
  const add = useWrite(() => api.addLink(url.trim(), goalId), onDone)
  return (
    <Frame onSubmit={() => add.mutate(undefined)}>
      <TextInput
        label="Link"
        type="url"
        required
        value={url}
        onChange={(e) => setUrl(e.target.value)}
        placeholder="https://docs.docker.com/get-started/"
        hint="An article, docs page, PDF, EPUB or YouTube video (its transcript is read)."
        autoFocus
      />
      <Submit pending={add.isPending} label="Add link" error={add.error} />
    </Frame>
  )
}

function FileForm({ goalId, onDone }: { goalId: number; onDone: () => void }) {
  const [file, setFile] = useState<File | null>(null)
  const id = useId()
  const add = useWrite(() => api.uploadResource(file!, goalId), onDone)
  return (
    <Frame onSubmit={() => file && add.mutate(undefined)}>
      <Field label="File" id={id} hint="PDF, EPUB, Markdown, text or HTML. It is saved in your inbox folder and read.">
        <input
          id={id}
          type="file"
          required
          accept=".pdf,.epub,.md,.markdown,.txt,.html"
          onChange={(e) => setFile(e.target.files?.[0] ?? null)}
          className="mt-1.5 block w-full text-body-sm text-ink-muted file:mr-3 file:h-9 file:rounded-md file:border file:border-hairline-strong file:bg-surface-1 file:px-3 file:text-body-sm file:text-ink hover:file:border-ink-subtle"
        />
      </Field>
      <Submit pending={add.isPending} label="Upload" error={add.error} />
    </Frame>
  )
}

function TextForm({ goalId, onDone }: { goalId: number; onDone: () => void }) {
  const [title, setTitle] = useState('')
  const [text, setText] = useState('')
  const add = useWrite(() => api.addText(title.trim(), text, goalId), onDone)
  return (
    <Frame onSubmit={() => add.mutate(undefined)}>
      <TextInput label="Title" required value={title} onChange={(e) => setTitle(e.target.value)} autoFocus />
      <TextArea
        label="Text"
        required
        rows={8}
        value={text}
        onChange={(e) => setText(e.target.value)}
        hint="A syllabus, course outline or notes. Markdown headings become sections you can cite."
      />
      <Submit pending={add.isPending} label="Save text" error={add.error} />
    </Frame>
  )
}

function LibraryForm({ goalId, onDone }: { goalId: number; onDone: () => void }) {
  const library = useQuery({ queryKey: ['library'], queryFn: api.library })
  const [pick, setPick] = useState('')
  const id = useId()
  const link = useWrite(() => api.setResourceGoal(Number(pick), goalId), onDone)
  const others = (library.data ?? []).filter((r) => r.goal_id !== goalId)
  if (library.data && others.length === 0)
    return <p className="text-body-sm text-ink-subtle">Everything in your library is already linked to this goal.</p>
  return (
    <Frame onSubmit={() => pick && link.mutate(undefined)}>
      <Field label="Resource" id={id} hint="Linking moves it to this goal's Sources.">
        <select
          id={id}
          required
          value={pick}
          onChange={(e) => setPick(e.target.value)}
          className="mt-1.5 h-9 w-full rounded-md border border-hairline-strong bg-surface-1 px-3 text-body text-ink hover:border-ink-subtle"
        >
          <option value="">Choose a resource…</option>
          {others.map((r) => (
            <option key={r.id} value={r.id}>
              {r.title}
            </option>
          ))}
        </select>
      </Field>
      <Submit pending={link.isPending} label="Link to this goal" error={link.error} />
    </Frame>
  )
}

export function AddResource({ goalId }: { goalId: number }) {
  const [open, setOpen] = useState(false)
  const [tab, setTab] = useState<Tab>('link')
  const base = useId()
  const tabId = (t: Tab) => `${base}-${t}`
  if (!open)
    return (
      <Button className="mt-3" onClick={() => setOpen(true)}>
        <Plus size={15} aria-hidden /> Add a resource
      </Button>
    )
  const done = () => setOpen(false)
  return (
    <div className="mt-4 max-w-[640px] rounded-lg border border-hairline-strong bg-surface-1 p-5">
      <div className="flex flex-wrap items-center justify-between gap-2">
        <h3 className="font-display text-body font-bold text-ink">Add a resource</h3>
        <Button variant="quiet" onClick={done}>
          Cancel
        </Button>
      </div>
      <div role="tablist" aria-label="How to add it" className="mt-3 flex flex-wrap gap-1">
        {TABS.map((t) => (
          <button
            key={t.value}
            type="button"
            role="tab"
            id={tabId(t.value)}
            aria-selected={tab === t.value}
            onClick={() => setTab(t.value)}
            className={`h-8 rounded-full border px-3 text-body-sm transition-colors duration-150 ${
              tab === t.value
                ? 'border-ink bg-surface-2 font-medium text-ink'
                : 'border-hairline-strong text-ink-subtle hover:text-ink'
            }`}
          >
            {t.label}
          </button>
        ))}
      </div>
      <div role="tabpanel" aria-labelledby={tabId(tab)} className="mt-4">
        {tab === 'link' && <LinkForm goalId={goalId} onDone={done} />}
        {tab === 'file' && <FileForm goalId={goalId} onDone={done} />}
        {tab === 'text' && <TextForm goalId={goalId} onDone={done} />}
        {tab === 'library' && <LibraryForm goalId={goalId} onDone={done} />}
      </div>
    </div>
  )
}

/** Take a resource off this goal's list. It stays in the library, and topics can still cite it. */
export function UnlinkResource({ resourceId, title }: { resourceId: number; title: string }) {
  const unlink = useWrite(() => api.setResourceGoal(resourceId, null))
  return (
    <IconButton
      label={`Unlink ${title} from this goal`}
      className="size-7"
      disabled={unlink.isPending}
      onClick={() => unlink.mutate(undefined)}
    >
      <Unlink size={14} aria-hidden />
    </IconButton>
  )
}
