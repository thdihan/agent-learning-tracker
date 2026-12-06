import { useQueryClient } from '@tanstack/react-query'
import { useEffect, useState } from 'react'
import { eventsUrl } from './api'

export type LiveState = 'connecting' | 'live' | 'offline'

/** Refetches every query whenever an agent tool call commits on the server. */
export function useLiveUpdates(): LiveState {
  const queryClient = useQueryClient()
  const [state, setState] = useState<LiveState>('connecting')

  useEffect(() => {
    const source = new EventSource(eventsUrl())
    let first = true
    source.addEventListener('open', () => setState('live'))
    source.addEventListener('error', () => setState(source.readyState === EventSource.CLOSED ? 'offline' : 'connecting'))
    source.addEventListener('change', () => {
      setState('live')
      if (first) {
        first = false
        return
      }
      void queryClient.invalidateQueries()
    })
    return () => source.close()
  }, [queryClient])

  return state
}
