import { useMutation, useQueryClient } from '@tanstack/react-query'
import { Trash2 } from 'lucide-react'
import { useId, useState } from 'react'
import { useSearchParams } from 'react-router-dom'
import { api, type GoalSnapshot } from '../lib/api'

const norm = (s: string) => s.trim().replace(/\s+/g, ' ').toLowerCase()

/** The learner deletes their own goal. Typing the title guards against deleting the wrong one. */
export function DeleteGoal({ goal }: { goal: { id: number; title: string } }) {
  const [open, setOpen] = useState(false)
  const [typed, setTyped] = useState('')
  const queryClient = useQueryClient()
  const inputId = useId()
  const [, setParams] = useSearchParams()
  const mutation = useMutation({
    mutationFn: () => api.deleteGoal(goal.id, typed),
    onSuccess: () => {
      // Drop the goal everywhere at once, so nothing asks the server for it again.
      queryClient.setQueryData<GoalSnapshot[]>(['goals'], (list) => list?.filter((g) => g.goal_id !== goal.id))
      setParams({}, { replace: true })
      queryClient.removeQueries({ predicate: (q) => q.queryKey[0] !== 'goals' && q.queryKey.includes(goal.id) })
      void queryClient.invalidateQueries({ queryKey: ['goals'] })
    },
  })
  const matches = norm(typed) === norm(goal.title)

  if (!open)
    return (
      <section className="mt-12 border-t border-hairline pt-6 pb-10">
        <button
          type="button"
          onClick={() => setOpen(true)}
          className="inline-flex h-8 items-center gap-2 rounded-md px-2 text-body-sm text-ink-subtle transition-colors duration-150 hover:bg-surface-1 hover:text-danger"
        >
          <Trash2 size={14} aria-hidden />
          Delete this goal
        </button>
      </section>
    )

  return (
    <section className="mt-12 border-t border-hairline pt-6 pb-10" aria-labelledby={`${inputId}-title`}>
      <div className="max-w-[620px] rounded-md border border-danger/40 bg-surface-1 p-5">
        <h2 id={`${inputId}-title`} className="text-heading text-ink">
          Delete “{goal.title}”?
        </h2>
        <p className="mt-2 text-body-sm text-ink-muted">
          This removes the roadmap, its plans, logs and the progress they recorded, waiting proposals and note
          sheets. Your resources stay in the library, and your notes stay in the notes folder's git
          history. You can't undo this.
        </p>
        <form
          className="mt-4"
          onSubmit={(e) => {
            e.preventDefault()
            if (matches) mutation.mutate()
          }}
        >
          <label htmlFor={inputId} className="block text-body-sm text-ink-subtle">
            Type the goal's title to confirm
          </label>
          <input
            id={inputId}
            value={typed}
            onChange={(e) => setTyped(e.target.value)}
            autoComplete="off"
            spellCheck={false}
            placeholder={goal.title}
            className="mt-1.5 h-9 w-full rounded-md border border-hairline bg-canvas px-3 text-body text-ink placeholder:text-ink-subtle hover:border-hairline-strong"
          />
          {mutation.isError && (
            <p role="alert" className="mt-2 text-body-sm text-danger">
              {mutation.error.message}
            </p>
          )}
          <div className="mt-4 flex flex-wrap gap-2">
            <button
              type="submit"
              disabled={!matches || mutation.isPending}
              className="h-8 rounded-md bg-danger px-3 text-body-sm font-medium text-on-primary transition-opacity duration-150 hover:opacity-90 disabled:cursor-not-allowed disabled:opacity-50"
            >
              {mutation.isPending ? 'Deleting…' : 'Delete goal'}
            </button>
            <button
              type="button"
              onClick={() => {
                setOpen(false)
                setTyped('')
                mutation.reset()
              }}
              className="h-8 rounded-md border border-hairline px-3 text-body-sm text-ink-muted transition-colors duration-150 hover:border-hairline-strong hover:text-ink"
            >
              Cancel
            </button>
          </div>
        </form>
      </div>
    </section>
  )
}
