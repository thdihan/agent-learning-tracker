import { useState } from 'react'
import { api, type LearnerProfile } from '../lib/api'
import { useWrite } from '../lib/useWrite'
import { Button, FormError } from './Form'
import { RichText } from './RichText'

const MAX = 4000

const STARTER = `## What works for me


## What doesn't


## When I study best


## How I like to be quizzed


## What I'm aiming for
`

/**
 * The learner's own page on how they learn. Every agent, Plan with AI and quiz generation read it.
 * Agents only add dated lines under "Noticed by your agent", after the learner agreed.
 */
export function HowILearnSection({
  profile,
  saved,
  setSaved,
}: {
  profile: LearnerProfile
  saved: boolean
  setSaved: (saved: boolean) => void
}) {
  const [text, setText] = useState(profile.how_i_learn ?? '')
  const [preview, setPreview] = useState(false)
  const save = useWrite((body: string) => api.updateProfile({ how_i_learn: body }), () => setSaved(true))
  const changed = text !== (profile.how_i_learn ?? '')
  const over = text.length > MAX
  return (
    <section aria-labelledby="how-heading">
      <div className="flex flex-wrap items-baseline justify-between gap-3">
        <h2 id="how-heading" className="text-heading text-ink">
          How I learn
        </h2>
        <div className="flex gap-1" role="group" aria-label="View">
          {(['Write', 'Preview'] as const).map((label) => {
            const on = preview === (label === 'Preview')
            return (
              <button
                key={label}
                type="button"
                aria-pressed={on}
                onClick={() => setPreview(label === 'Preview')}
                className={`h-7 rounded-sm px-2.5 text-body-sm transition-colors duration-150 ${
                  on ? 'bg-surface-2 text-ink' : 'text-ink-subtle hover:bg-surface-1 hover:text-ink-muted'
                }`}
              >
                {label}
              </button>
            )
          })}
        </div>
      </div>
      <p className="mt-1 max-w-[68ch] text-body-sm text-ink-subtle">
        In your own words: what works for you, what doesn't, when you study best, how you like to be quizzed. Your agent
        follows it when it plans, quizzes and suggests, and so do Plan with AI and quiz generation. Your agent can add a
        line under <em>Noticed by your agent</em> when you agree; it never changes what you wrote.
      </p>
      {preview ? (
        <div className="mt-4 min-h-40 rounded-md border border-hairline bg-surface-1 px-4 py-3">
          {text.trim() ? (
            <RichText text={text} className="text-body leading-relaxed text-ink" />
          ) : (
            <p className="text-body-sm text-ink-subtle">Nothing written yet.</p>
          )}
        </div>
      ) : (
        <>
          <label htmlFor="how-i-learn" className="sr-only">
            How I learn, in Markdown
          </label>
          <textarea
            id="how-i-learn"
            rows={12}
            value={text}
            onChange={(e) => {
              setText(e.target.value)
              setSaved(false)
            }}
            placeholder="Markdown works here: headings, lists, emphasis."
            className="mt-4 w-full rounded-md border border-hairline-strong bg-surface-1 px-3 py-2 font-mono text-body-sm leading-relaxed text-ink placeholder:text-ink-subtle hover:border-ink-subtle focus:border-primary"
          />
        </>
      )}
      <p className={`mt-1 text-caption tabular ${over ? 'text-danger' : 'text-ink-subtle'}`}>
        {text.length.toLocaleString()} of {MAX.toLocaleString()} characters
      </p>
      <FormError error={save.error} />
      <div className="mt-3 flex flex-wrap items-center gap-3">
        <Button variant="primary" disabled={!changed || over || save.isPending} onClick={() => save.mutate(text)}>
          {save.isPending ? 'Saving…' : 'Save page'}
        </Button>
        {!text.trim() && (
          <Button
            onClick={() => {
              setText(STARTER)
              setPreview(false)
            }}
          >
            Start from headings
          </Button>
        )}
        {saved && !changed && (
          <span role="status" className="text-body-sm text-ink-subtle">
            Saved. You can undo it on Changes.
          </span>
        )}
      </div>
    </section>
  )
}
