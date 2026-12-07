import { useQuery, useQueryClient } from '@tanstack/react-query'
import { useEffect, useRef } from 'react'
import { api, type AiPlanJob } from './api'

/** The latest Plan with AI job for a goal. Polls while it runs; the plan itself arrives via live updates. */
export function useAiPlanJob(goalId: number): AiPlanJob | null {
  const queryClient = useQueryClient()
  const job = useQuery({
    queryKey: ['ai-plan', goalId],
    queryFn: () => api.aiPlanJob(goalId),
    refetchInterval: (query) => (query.state.data?.status === 'running' ? 3000 : false),
  })
  const status = job.data?.status
  const previous = useRef(status)
  useEffect(() => {
    if (previous.current === 'running' && status === 'done') {
      void queryClient.invalidateQueries({ queryKey: ['plan', goalId] })
      void queryClient.invalidateQueries({ queryKey: ['goals'] })
    }
    previous.current = status
  }, [status, goalId, queryClient])
  return job.data ?? null
}
