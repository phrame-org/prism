import { useEffect, useState } from 'react'
import { fetchCohortSurvivalComparison } from '../api/client'
import type { CohortFilters, CohortSurvivalComparison, SavedCohort, SurvivalTests } from '../types'
import { savedKey } from '../utils/cohortCompare'

type Settled = {
  requestKey: string
  status: 'ready' | 'error'
  byKey: Record<string, CohortSurvivalComparison>
}

const NONE: Record<string, CohortSurvivalComparison> = {}

/**
 * Survival tests of each saved comparison cohort against the primary cohort,
 * keyed by series key ('saved:<id>'). One request covers all pairs and is
 * re-issued (debounced, like the metrics fetch) whenever the primary filters
 * or the selection change.
 *
 * `status` tells the three non-ready cases apart: `idle` (nothing compared),
 * `loading` (request pending — including the moment the inputs change, so a
 * result is never returned for filters it was not computed from), and `error`
 * (the request failed; the UI must say so rather than show nothing).
 */
export function useCohortSurvivalTests(
  primaryFilters: CohortFilters,
  cohorts: SavedCohort[],
  debounceMs = 400,
): SurvivalTests {
  const requestKey = cohorts.length === 0
    ? ''
    : JSON.stringify([primaryFilters, cohorts.map(c => [c.id, c.filters])])
  const [settled, setSettled] = useState<Settled>({ requestKey: '', status: 'ready', byKey: NONE })

  useEffect(() => {
    if (!requestKey) return
    let cancelled = false
    const timer = setTimeout(() => {
      fetchCohortSurvivalComparison(
        primaryFilters,
        cohorts.map(c => ({ key: savedKey(c.id), filters: c.filters })),
      )
        .then(comparisons => {
          if (cancelled) return
          setSettled({ requestKey, status: 'ready', byKey: Object.fromEntries(comparisons.map(c => [c.key, c])) })
        })
        .catch(() => {
          if (!cancelled) setSettled({ requestKey, status: 'error', byKey: NONE })
        })
    }, debounceMs)
    return () => {
      cancelled = true
      clearTimeout(timer)
    }
    // requestKey is the serialised form of primaryFilters and cohorts.
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [requestKey, debounceMs])

  if (!requestKey) return { status: 'idle', byKey: NONE }
  if (settled.requestKey !== requestKey) return { status: 'loading', byKey: NONE }
  return { status: settled.status, byKey: settled.byKey }
}
