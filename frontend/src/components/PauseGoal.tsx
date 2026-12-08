import { Pause, Play } from 'lucide-react'
import { api } from '../lib/api'
import { useWrite } from '../lib/useWrite'
import { Button, FormError } from './Form'

/** Pause a roadmap (kept, but left out of Today and planning) or resume it. Undo on Changes. */
export function PauseGoal({ goalId, paused, variant = 'quiet' }: { goalId: number; paused: boolean; variant?: 'quiet' | 'primary' }) {
  const write = useWrite(() => api.pauseGoal(goalId, !paused))
  return (
    <>
      <Button
        variant={variant}
        className={variant === 'quiet' ? 'h-9' : ''}
        disabled={write.isPending}
        onClick={() => write.mutate(undefined)}
        title={paused ? 'Plan days for this roadmap again' : 'Keep its progress, but leave it out of Today and planning'}
      >
        {paused ? <Play size={14} aria-hidden /> : <Pause size={14} aria-hidden />}
        {paused ? 'Resume' : 'Pause'}
      </Button>
      <FormError error={write.error} />
    </>
  )
}
