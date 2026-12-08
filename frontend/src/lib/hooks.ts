import { useQuery } from '@tanstack/react-query'
import { useEffect, useRef, useState, useSyncExternalStore } from 'react'
import { useSearchParams } from 'react-router-dom'
import { api } from './api'

/** Adds the one-shot highlight class whenever `value` changes after the first render. */
export function useJustChanged(value: unknown): string {
  const prev = useRef(value)
  const [tick, setTick] = useState(0)
  useEffect(() => {
    if (prev.current !== value) {
      prev.current = value
      setTick((t) => t + 1)
    }
  }, [value])
  return tick > 0 ? `just-changed changed-${tick % 2}` : ''
}

export function useSelectedGoal() {
  const goals = useQuery({ queryKey: ['goals'], queryFn: api.goals })
  const [params, setParams] = useSearchParams()
  const requested = Number(params.get('goal'))
  const list = goals.data ?? []
  const selected =
    list.find((g) => g.goal_id === requested) ?? list.find((g) => g.status === 'active') ?? list.at(0) ?? null
  const select = (id: number) => setParams({ goal: String(id) })
  return { goals, list, selected, select }
}


const darkQuery = '(prefers-color-scheme: dark)'

/** The system colour scheme, kept in step when it changes. The dashboard follows it. */
export function useColorScheme(): 'dark' | 'light' {
  return useSyncExternalStore(
    (onChange) => {
      const mq = window.matchMedia(darkQuery)
      mq.addEventListener('change', onChange)
      return () => mq.removeEventListener('change', onChange)
    },
    () => (window.matchMedia(darkQuery).matches ? 'dark' : 'light'),
    () => 'light',
  )
}
