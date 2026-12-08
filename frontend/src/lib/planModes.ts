import type { PlanMode } from './api'

/** Plan and block modes, in the order the forms offer them. */
export const MODES: readonly { value: PlanMode; label: string }[] = [
  { value: 'learn', label: 'Learn' },
  { value: 'practice', label: 'Practice' },
  { value: 'code', label: 'Code' },
  { value: 'project', label: 'Project' },
  { value: 'revise', label: 'Revise' },
  { value: 'mixed', label: 'Mixed' },
]
