import { act, renderHook } from '@testing-library/react'
import { afterEach, beforeEach, describe, expect, it, vi } from 'vitest'
import { useAnalytics } from '../useAnalytics'
import * as client from '../../api/client'
import type { MetricsResponse } from '../../types'

vi.mock('../../api/client', () => ({ fetchMetrics: vi.fn(), fetchFormSettings: vi.fn() }))

const metrics = (count: number) => ({ cohort: { count } }) as unknown as MetricsResponse
const fetchMetrics = () => vi.mocked(client.fetchMetrics)

/** Let the 400 ms debounce fire and pending promises settle. */
const settle = () => act(async () => { await vi.advanceTimersByTimeAsync(450) })

describe('useAnalytics — which filters the metrics on screen belong to', () => {
  beforeEach(() => {
    vi.useFakeTimers()
    vi.clearAllMocks()
    vi.mocked(client.fetchFormSettings).mockResolvedValue({ diseases: [] } as never)
  })
  afterEach(() => vi.useRealTimers())

  it('records the filters each metrics payload was fetched with', async () => {
    fetchMetrics().mockResolvedValue(metrics(10))
    const { result } = renderHook(() => useAnalytics())
    expect(result.current.metricsFilters).toBeNull()
    await settle()
    expect(result.current.metrics?.cohort.count).toBe(10)
    expect(result.current.metricsFilters).toBe(result.current.filters)

    fetchMetrics().mockResolvedValue(metrics(4))
    act(() => result.current.updateFilter('age_min', 60))
    // The curve on screen is still the old cohort's until the fetch lands
    expect(result.current.metricsFilters).not.toBe(result.current.filters)
    await settle()
    expect(result.current.metrics?.cohort.count).toBe(4)
    expect(result.current.metricsFilters).toBe(result.current.filters)
  })

  it('keeps pointing at the old filters when a fetch fails, so nothing claims the stale curve is current', async () => {
    fetchMetrics().mockResolvedValueOnce(metrics(10))
    const { result } = renderHook(() => useAnalytics())
    await settle()
    const loadedWith = result.current.filters

    fetchMetrics().mockRejectedValueOnce(new Error('boom'))
    act(() => result.current.updateFilter('age_min', 60))
    await settle()

    expect(result.current.error).toMatch(/Failed/)
    expect(result.current.metrics?.cohort.count).toBe(10)          // stale curve stays on screen
    expect(result.current.metricsFilters).toBe(loadedWith)
    expect(result.current.metricsFilters).not.toEqual(result.current.filters)
  })

  it('does not let a slow response to earlier filters land on top of a newer one', async () => {
    let resolveSlow!: (m: MetricsResponse) => void
    fetchMetrics().mockReturnValueOnce(new Promise(r => { resolveSlow = r }))
    const { result } = renderHook(() => useAnalytics())
    await settle()                                   // first request is now in flight

    fetchMetrics().mockResolvedValueOnce(metrics(4))
    act(() => result.current.updateFilter('age_min', 60))
    await settle()
    expect(result.current.metrics?.cohort.count).toBe(4)
    const current = result.current.filters

    await act(async () => { resolveSlow(metrics(999)) })
    expect(result.current.metrics?.cohort.count).toBe(4)
    expect(result.current.metricsFilters).toBe(current)
    expect(result.current.loading).toBe(false)
  })

  it('does not let a late failure of an earlier request raise an error over newer data', async () => {
    let rejectSlow!: (e: Error) => void
    fetchMetrics().mockReturnValueOnce(new Promise((_, r) => { rejectSlow = r }))
    const { result } = renderHook(() => useAnalytics())
    await settle()

    fetchMetrics().mockResolvedValueOnce(metrics(4))
    act(() => result.current.updateFilter('age_min', 60))
    await settle()

    await act(async () => { rejectSlow(new Error('late')) })
    expect(result.current.error).toBeNull()
    expect(result.current.metrics?.cohort.count).toBe(4)
  })
})
