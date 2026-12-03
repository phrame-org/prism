import { useEffect, useState } from 'react'
import { fetchCohortSurvivalComparison } from '../api/client'
import type { CohortFilters, CohortSurvivalComparison, SavedCohort } from '../types'
import { savedKey } from '../utils/cohortCompare'

type State = { requestKey: string; byKey: Record<string, CohortSurvivalComparison> }

const NONE: Record<string, CohortSurvivalComparison> = {}

/**
 * Survival tests of each saved comparison cohort against the primary cohort,
 * keyed by series key ('saved:<id>'). One request covers all pairs and is
 * re-issued (debounced, like the metrics fetch) whenever the primary filters
 * or the selection change.
 *
 * Results are only returned for the exact filters they were computed from: a
 * test must never sit under curves it does not describe, so while a request
 * is in flight — or if it fails — the result is empty and no table is shown.
 */
export function useCohortSurvivalTests(
  primaryFilters: CohortFilters,
  cohorts: SavedCohort[],
  debounceMs = 400,
): Record<string, CohortSurvivalComparison> {
  const requestKey = cohorts.length === 0
    ? ''
    : JSON.stringify([primaryFilters, cohorts.map(c => [c.id, c.filters])])
  const [state, setState] = useState<State>({ requestKey: '', byKey: NONE })

  useEffect(() => {
    if (!requestKey) return
    let cancelled = false
    const timer = setTimeout(() => {
      fetchCohortSurvivalComparison(
        primaryFilters,
        cohorts.map(c => ({ key: savedKey(c.id), filters: c.filters })),
      )
        .then(comparisons => {
          if (!cancelled) setState({ requestKey, byKey: Object.fromEntries(comparisons.map(c => [c.key, c])) })
        })
        .catch(() => {
          if (!cancelled) setState({ requestKey, byKey: NONE })
        })
    }, debounceMs)
    return () => {
      cancelled = true
      clearTimeout(timer)
    }
    // requestKey is the serialised form of primaryFilters and cohorts.
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [requestKey, debounceMs])

  return state.requestKey === requestKey ? state.byKey : NONE
}
