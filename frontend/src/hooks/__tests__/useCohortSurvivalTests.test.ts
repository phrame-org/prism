import { act, renderHook, waitFor } from '@testing-library/react'
import { describe, it, expect, vi, beforeEach } from 'vitest'
import { useCohortSurvivalTests } from '../useCohortSurvivalTests'
import * as client from '../../api/client'
import type { CohortFilters, CohortSurvivalComparison, SavedCohort } from '../../types'

vi.mock('../../api/client', () => ({ fetchCohortSurvivalComparison: vi.fn() }))

const cohort = (id: number): SavedCohort => ({
  id, name: `c${id}`, description: '', filters: { disease: 'Multiple Myeloma', stage: [`S${id}`] },
  created_at: '', updated_at: '',
})
const result = (key: string, overlap = 0): CohortSurvivalComparison => ({
  key, overlap, different_diseases: false, reference_post_baseline: [], cohort_post_baseline: [],
  os: null, pfs: null, efs: null,
})

const primary: CohortFilters = { disease: 'Multiple Myeloma', stage: ['S0'] }
const fetchTests = () => vi.mocked(client.fetchCohortSurvivalComparison)

describe('useCohortSurvivalTests', () => {
  beforeEach(() => vi.clearAllMocks())

  it('sends the primary filters as the reference and each cohort’s filters under its series key', async () => {
    fetchTests().mockResolvedValue([result('saved:1'), result('saved:2', 5)])
    const cohorts = [cohort(1), cohort(2)]
    const { result: hook } = renderHook(() => useCohortSurvivalTests(primary, cohorts, 0))
    expect(hook.current).toEqual({ status: 'loading', byKey: {} })
    await waitFor(() => expect(hook.current.status).toBe('ready'))
    expect(Object.keys(hook.current.byKey)).toEqual(['saved:1', 'saved:2'])
    expect(fetchTests()).toHaveBeenCalledTimes(1)
    expect(fetchTests()).toHaveBeenCalledWith(primary, [
      { key: 'saved:1', filters: cohort(1).filters },
      { key: 'saved:2', filters: cohort(2).filters },
    ])
    expect(hook.current.byKey['saved:2'].overlap).toBe(5)
  })

  it('is idle, and makes no request, when nothing is being compared', async () => {
    const { result: hook } = renderHook(() => useCohortSurvivalTests(primary, [], 0))
    await act(async () => { await new Promise(r => setTimeout(r, 5)) })
    expect(fetchTests()).not.toHaveBeenCalled()
    expect(hook.current).toEqual({ status: 'idle', byKey: {} })
  })

  it('goes back to loading the moment the primary filters change, then refetches', async () => {
    fetchTests().mockResolvedValueOnce([result('saved:1', 3)])
    const cohorts = [cohort(1)]
    const { result: hook, rerender } = renderHook(
      ({ filters }) => useCohortSurvivalTests(filters, cohorts, 0),
      { initialProps: { filters: primary } },
    )
    await waitFor(() => expect(hook.current.byKey['saved:1']?.overlap).toBe(3))

    let resolve!: (v: CohortSurvivalComparison[]) => void
    fetchTests().mockReturnValueOnce(new Promise(r => { resolve = r }))
    rerender({ filters: { ...primary, stage: ['S9'] } })
    // The old test describes curves that are no longer on screen
    expect(hook.current).toEqual({ status: 'loading', byKey: {} })
    await waitFor(() => expect(fetchTests()).toHaveBeenCalledTimes(2))
    await act(async () => resolve([result('saved:1', 0)]))
    expect(hook.current.status).toBe('ready')
    expect(hook.current.byKey['saved:1'].overlap).toBe(0)
  })

  it('ignores a response that arrives after the selection has moved on', async () => {
    let resolveFirst!: (v: CohortSurvivalComparison[]) => void
    fetchTests()
      .mockReturnValueOnce(new Promise(r => { resolveFirst = r }))
      .mockResolvedValueOnce([result('saved:2', 9)])
    const { result: hook, rerender } = renderHook(
      ({ cohorts }) => useCohortSurvivalTests(primary, cohorts, 0),
      { initialProps: { cohorts: [cohort(1)] } },
    )
    await waitFor(() => expect(fetchTests()).toHaveBeenCalledTimes(1))
    rerender({ cohorts: [cohort(2)] })
    await waitFor(() => expect(hook.current.byKey['saved:2']?.overlap).toBe(9))
    await act(async () => resolveFirst([result('saved:1', 1)]))
    expect(Object.keys(hook.current.byKey)).toEqual(['saved:2'])
  })

  it('does not refetch when a cohort is only renamed', async () => {
    fetchTests().mockResolvedValue([result('saved:1')])
    const { result: hook, rerender } = renderHook(
      ({ cohorts }) => useCohortSurvivalTests(primary, cohorts, 0),
      { initialProps: { cohorts: [cohort(1)] } },
    )
    await waitFor(() => expect(hook.current.status).toBe('ready'))
    rerender({ cohorts: [{ ...cohort(1), name: 'renamed' }] })
    expect(hook.current.status).toBe('ready')
    expect(fetchTests()).toHaveBeenCalledTimes(1)
  })

  it('debounces rapid filter edits into one request', async () => {
    fetchTests().mockResolvedValue([result('saved:1')])
    const cohorts = [cohort(1)]
    const { result: hook, rerender } = renderHook(
      ({ filters }) => useCohortSurvivalTests(filters, cohorts, 30),
      { initialProps: { filters: primary } },
    )
    rerender({ filters: { ...primary, age_min: 6 } })
    rerender({ filters: { ...primary, age_min: 65 } })
    await waitFor(() => expect(hook.current.status).toBe('ready'))
    expect(fetchTests()).toHaveBeenCalledTimes(1)
    expect(fetchTests().mock.calls[0][0]).toEqual({ ...primary, age_min: 65 })
  })

  it('reports an error — distinct from loading — when the request fails', async () => {
    fetchTests().mockRejectedValue(new Error('boom'))
    const { result: hook } = renderHook(() => useCohortSurvivalTests(primary, [cohort(1)], 0))
    expect(hook.current.status).toBe('loading')
    await waitFor(() => expect(hook.current.status).toBe('error'))
    expect(hook.current.byKey).toEqual({})
  })

  it('recovers from an error when the inputs change and the next request succeeds', async () => {
    fetchTests().mockRejectedValueOnce(new Error('boom')).mockResolvedValueOnce([result('saved:1')])
    const cohorts = [cohort(1)]
    const { result: hook, rerender } = renderHook(
      ({ filters }) => useCohortSurvivalTests(filters, cohorts, 0),
      { initialProps: { filters: primary } },
    )
    await waitFor(() => expect(hook.current.status).toBe('error'))
    rerender({ filters: { ...primary, age_min: 60 } })
    expect(hook.current.status).toBe('loading')
    await waitFor(() => expect(hook.current.status).toBe('ready'))
  })
})
