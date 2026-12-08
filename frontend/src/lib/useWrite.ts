import { useMutation, useQueryClient } from '@tanstack/react-query'

/** A learner edit: run it, then refresh every view (the live stream would too, a moment later). */
export function useWrite<TArgs, TResult>(fn: (args: TArgs) => Promise<TResult>, onDone?: (r: TResult) => void) {
  const qc = useQueryClient()
  return useMutation({
    mutationFn: fn,
    onSuccess: (r) => {
      void qc.invalidateQueries()
      onDone?.(r)
    },
  })
}
