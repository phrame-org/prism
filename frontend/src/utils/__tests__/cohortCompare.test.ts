import { describe, it, expect } from 'vitest'
import {
  buildSeries, COHORT_COLORS, MAX_SERIES, mergeCategorySeries, pctOf, savedKey, seriesKey, testsForCurves,
} from '../cohortCompare'
import type { CohortFilters, CohortSurvivalComparison, MetricsResponse, SurvivalTests } from '../../types'

const m = (count: number) => ({ cohort: { count } }) as unknown as MetricsResponse
const test = (key: string): CohortSurvivalComparison => ({
  key, overlap: 0, different_diseases: false, reference_post_baseline: [], cohort_post_baseline: [],
  os: null, pfs: null, efs: null,
})

describe('buildSeries', () => {
  it('puts the primary cohort first with the first color', () => {
    const s = buildSeries({ label: 'Current cohort', metrics: m(10) }, [{ id: 7, label: 'Saved', metrics: m(5) }])
    expect(s.map(x => x.key)).toEqual(['primary', 'saved:7'])
    expect(s[0].color).toBe(COHORT_COLORS[0])
    expect(s[1].color).toBe(COHORT_COLORS[1])
    expect(s[1].loading).toBe(false)
  })

  it('caps the series at five cohorts', () => {
    const comparisons = [1, 2, 3, 4, 5, 6].map(id => ({ id, label: `c${id}`, metrics: null, loading: true }))
    const s = buildSeries({ label: 'p', metrics: null }, comparisons)
    expect(s).toHaveLength(MAX_SERIES)
    expect(s[4].key).toBe('saved:4')
    expect(s[4].loading).toBe(true)
  })

  it('attaches each saved cohort’s survival test by series key, never to the primary', () => {
    const s = buildSeries(
      { label: 'p', metrics: m(10) },
      [{ id: 7, label: 'a', metrics: m(5) }, { id: 8, label: 'b', metrics: m(5) }],
      { status: 'ready', byKey: { 'saved:7': test('saved:7'), primary: test('primary') } },
    )
    expect(s[0].vsPrimary).toBeUndefined()
    expect(s[0].testsStatus).toBeUndefined()
    expect(s[1].vsPrimary).toEqual(test('saved:7'))
    expect(s[2].vsPrimary).toBeNull()
    expect(s.slice(1).map(x => x.testsStatus)).toEqual(['ready', 'ready'])
    expect(savedKey(7)).toBe('saved:7')
  })

  it('carries the request state so a failure can be shown', () => {
    const s = buildSeries({ label: 'p', metrics: null }, [{ id: 7, label: 'a', metrics: null }], { status: 'error', byKey: {} })
    expect(s[1].testsStatus).toBe('error')
    expect(buildSeries({ label: 'p', metrics: null }, [{ id: 7, label: 'a', metrics: null }])[1].testsStatus).toBe('idle')
  })
})

describe('testsForCurves — a test never sits under curves it does not describe', () => {
  const ready: SurvivalTests = { status: 'ready', byKey: { 'saved:7': test('saved:7') } }
  const filters: CohortFilters = { disease: 'Multiple Myeloma', stage: ['ISS Stage I'] }

  it('passes the tests through when the primary metrics were fetched with the current filters', () => {
    expect(testsForCurves(ready, filters, filters)).toBe(ready)
    expect(testsForCurves(ready, { ...filters }, filters)).toBe(ready)     // equal by value
  })

  it('holds them back while the primary curve is still for the previous filters', () => {
    const held = testsForCurves(ready, filters, { ...filters, stage: ['ISS Stage III'] })
    expect(held).toEqual({ status: 'loading', byKey: {} })
  })

  it('holds them back before any metrics have loaded', () => {
    expect(testsForCurves(ready, null, filters).status).toBe('loading')
  })

  it('holds back an error too — it would describe the wrong curves just the same', () => {
    expect(testsForCurves({ status: 'error', byKey: {} }, filters, { ...filters, age_min: 60 }).status).toBe('loading')
    expect(testsForCurves({ status: 'error', byKey: {} }, filters, filters).status).toBe('error')
  })

  it('leaves idle alone when nothing is being compared', () => {
    expect(testsForCurves({ status: 'idle', byKey: {} }, null, filters).status).toBe('idle')
  })
})

describe('mergeCategorySeries', () => {
  it('keeps the first series order and appends categories only seen later', () => {
    const rows = mergeCategorySeries([
      [{ name: 'B', value: 1 }, { name: 'A', value: 2 }],
      [{ name: 'A', value: 3 }, { name: 'C', value: 4 }],
    ])
    expect(rows.map(r => r.name)).toEqual(['B', 'A', 'C'])
    expect(rows[1]).toEqual({ name: 'A', c0: 2, c1: 3 })
  })

  it('leaves a key unset when a series lacks the category or its value is null', () => {
    const rows = mergeCategorySeries([
      [{ name: 'X', value: 1 }],
      [{ name: 'X', value: null }, { name: 'Y', value: 9 }],
    ])
    expect(rows[0]).toEqual({ name: 'X', c0: 1 })
    expect(rows[1]).toEqual({ name: 'Y', c1: 9 })
    expect(seriesKey(2)).toBe('c2')
  })

  it('returns no rows for empty input', () => {
    expect(mergeCategorySeries([[], []])).toEqual([])
  })
})

describe('pctOf', () => {
  it('divides by the total and refuses a zero denominator', () => {
    expect(pctOf(1, 4)).toBe(25)
    expect(pctOf(1, 0)).toBeNull()
  })
})
