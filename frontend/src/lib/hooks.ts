import { useQuery } from '@tanstack/react-query'
import { useEffect, useRef, useState, useSyncExternalStore } from 'react'
import { useSearchParams } from 'react-router-dom'
import { api, type GoalSnapshot } from './api'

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

const REMEMBERED = 'lt.goal'

function remembered(): number {
  try {
    return Number(localStorage.getItem(REMEMBERED)) || 0
  } catch {
    return 0
  }
}

/** A roadmap that gets daily plans: approved and not paused. */
export const isRunning = (g: GoalSnapshot) => g.status === 'active' && !g.paused

/**
 * The roadmap the screen shows: `?goal=` in the URL, else the one picked last (remembered across
 * screens and visits), else the first running one.
 */
export function useSelectedGoal() {
  const goals = useQuery({ queryKey: ['goals'], queryFn: api.goals })
  const [params, setParams] = useSearchParams()
  const requested = Number(params.get('goal')) || remembered()
  const list = goals.data ?? []
  const selected =
    list.find((g) => g.goal_id === requested) ??
    list.find(isRunning) ??
    list.find((g) => g.status === 'active') ??
    list.at(0) ??
    null
  const select = (id: number) => {
    try {
      localStorage.setItem(REMEMBERED, String(id))
    } catch {
      // private mode: the URL still carries the choice
    }
    setParams({ goal: String(id) })
  }
  return { goals, list, selected, select, params, setParams }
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
