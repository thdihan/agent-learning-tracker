import { useQuery, useQueryClient } from '@tanstack/react-query'
import { useEffect } from 'react'
import { authApi, type AuthSession, SIGNED_OUT_EVENT } from './api'

export const SESSION_KEY = ['auth-session'] as const

/** Who is signed in. Refetched when any request finds the session gone. */
export function useSession() {
  const qc = useQueryClient()
  const session = useQuery({ queryKey: SESSION_KEY, queryFn: authApi.session, staleTime: Infinity, retry: 1 })
  useEffect(() => {
    const ended = () => void qc.invalidateQueries({ queryKey: SESSION_KEY })
    window.addEventListener(SIGNED_OUT_EVENT, ended)
    return () => window.removeEventListener(SIGNED_OUT_EVENT, ended)
  }, [qc])
  return session
}

/** Switch to another session (sign-in, sign-out): forget every view of the previous account's data. */
export function useAdoptSession() {
  const qc = useQueryClient()
  return (next: AuthSession) => {
    qc.removeQueries({ predicate: (q) => q.queryKey[0] !== SESSION_KEY[0] })
    qc.setQueryData(SESSION_KEY, next)
  }
}
