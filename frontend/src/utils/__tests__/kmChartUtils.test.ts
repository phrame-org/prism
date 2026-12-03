import { describe, it, expect } from 'vitest'
import { mergeKMCurves } from '../kmChartUtils'
import {
  atRiskAt, formatFollowUp, formatMedian, formatP, formatRateCI, formatRMST, formatRMSTDifference, kmTicks,
} from '../kmChartUtils'

describe('mergeKMCurves', () => {
  it('stops each curve at its observed follow-up and omits empty groups', () => {
    const result = mergeKMCurves([
      { key: 'short', curve: [{ time: 0, survival: 1 }, { time: 6, survival: 1 }] },
      { key: 'long', curve: [{ time: 0, survival: 1 }, { time: 12, survival: 1 }] },
      { key: 'empty', curve: [] },
    ])
    expect(result[1]).toEqual({ time: 6, short: 1, long: 1 })
    expect(result[2]).toEqual({ time: 12, long: 1 })
    expect(result[0]).not.toHaveProperty('empty')
  })

  it('returns an empty array when given no curves', () => {
    expect(mergeKMCurves([])).toEqual([])
  })

  it('handles a single curve with no CI fields', () => {
    const result = mergeKMCurves([
      {
        key: 'g0',
        curve: [
          { time: 0, survival: 1.0 },
          { time: 6, survival: 0.8 },
          { time: 12, survival: 0.6 },
        ],
      },
    ])

    expect(result).toHaveLength(3)
    expect(result[0]).toEqual({ time: 0, g0: 1.0 })
    expect(result[1]).toEqual({ time: 6, g0: 0.8 })
    expect(result[2]).toEqual({ time: 12, g0: 0.6 })
  })

  it('merges two curves onto a shared time axis with correct keys', () => {
    const result = mergeKMCurves([
      {
        key: 'g0',
        curve: [
          { time: 0, survival: 1.0 },
          { time: 6, survival: 0.7 },
        ],
      },
      {
        key: 'g1',
        curve: [
          { time: 0, survival: 1.0 },
          { time: 6, survival: 0.5 },
        ],
      },
    ])

    expect(result).toHaveLength(2)
    expect(result[0]).toEqual({ time: 0, g0: 1.0, g1: 1.0 })
    expect(result[1]).toEqual({ time: 6, g0: 0.7, g1: 0.5 })
  })

  it('uses step-function forward-fill for curves with different time points', () => {
    // g0 has an event at time 3; g1 does not — g1 should carry its last value
    const result = mergeKMCurves([
      {
        key: 'g0',
        curve: [
          { time: 0, survival: 1.0 },
          { time: 3, survival: 0.8 },
          { time: 9, survival: 0.6 },
        ],
      },
      {
        key: 'g1',
        curve: [
          { time: 0, survival: 1.0 },
          { time: 9, survival: 0.5 },
        ],
      },
    ])

    // Union of times: 0, 3, 9
    expect(result).toHaveLength(3)

    // time=0: both curves start at 1.0
    expect(result[0]).toMatchObject({ time: 0, g0: 1.0, g1: 1.0 })

    // time=3: g0 drops; g1 has no point at 3, so it forward-fills from time=0 → 1.0
    expect(result[1]).toMatchObject({ time: 3, g0: 0.8, g1: 1.0 })

    // time=9: both curves have an event
    expect(result[2]).toMatchObject({ time: 9, g0: 0.6, g1: 0.5 })
  })

  it('emits CI keys only when source points carry ci_lower / ci_upper', () => {
    const result = mergeKMCurves([
      {
        key: 'g0',
        curve: [
          { time: 0, survival: 1.0, ci_lower: 1.0, ci_upper: 1.0 },
          { time: 6, survival: 0.8, ci_lower: 0.65, ci_upper: 0.9 },
        ],
      },
    ])

    expect(result[1]).toMatchObject({
      time: 6,
      g0: 0.8,
      g0_lower: 0.65,
      g0_upper: 0.9,
    })
  })

  it('does not emit CI keys for curves without CI data', () => {
    const result = mergeKMCurves([
      {
        key: 'g0',
        curve: [
          { time: 0, survival: 1.0 },
          { time: 6, survival: 0.8 },
        ],
      },
    ])

    expect(result[1]).not.toHaveProperty('g0_lower')
    expect(result[1]).not.toHaveProperty('g0_upper')
  })

  it('returns time points sorted in ascending order', () => {
    const result = mergeKMCurves([
      {
        key: 'g0',
        curve: [
          { time: 12, survival: 0.5 },
          { time: 0, survival: 1.0 },
          { time: 6, survival: 0.75 },
        ],
      },
    ])

    const times = result.map(p => p.time)
    expect(times).toEqual([0, 6, 12])
  })

  it('uses the last curve value before or at the requested time (step-function)', () => {
    // At time=5, the most recent point at or before 5 for g0 is time=3 (survival=0.9)
    const result = mergeKMCurves([
      {
        key: 'g0',
        curve: [
          { time: 0, survival: 1.0 },
          { time: 3, survival: 0.9 },
          { time: 8, survival: 0.7 },
        ],
      },
      {
        key: 'g1',
        curve: [
          { time: 0, survival: 1.0 },
          { time: 5, survival: 0.85 },
        ],
      },
    ])

    // Union: 0, 3, 5, 8
    const at5 = result.find(p => p.time === 5)
    expect(at5).toBeDefined()
    // g0 at time=5 should forward-fill from time=3 → 0.9
    expect(at5!.g0).toBe(0.9)
    expect(at5!.g1).toBe(0.85)
  })

  it('defaults to survival 1.0 for a curve with no points at or before the requested time', () => {
    // g1 only has a point at time=10; at time=0 there is nothing before it → default 1.0
    const result = mergeKMCurves([
      {
        key: 'g0',
        curve: [{ time: 0, survival: 1.0 }],
      },
      {
        key: 'g1',
        curve: [{ time: 10, survival: 0.6 }],
      },
    ])

    const at0 = result.find(p => p.time === 0)
    expect(at0).toBeDefined()
    expect(at0!.g1).toBe(1.0)
  })
})

describe('kmTicks', () => {
  it('uses clinically familiar steps and covers the whole follow-up', () => {
    expect(kmTicks(35)).toEqual([0, 6, 12, 18, 24, 30, 36])
    expect(kmTicks(60)).toEqual([0, 12, 24, 36, 48, 60])
    expect(kmTicks(7.5)).toEqual([0, 1, 2, 3, 4, 5, 6, 7, 8])
    expect(kmTicks(200)).toEqual([0, 36, 72, 108, 144, 180, 216])
  })

  it('always ends at or beyond the last observed time', () => {
    for (const max of [0.4, 3, 11.9, 47, 123.4, 999, 5000]) {
      const ticks = kmTicks(max)
      expect(ticks[0]).toBe(0)
      expect(ticks[ticks.length - 1]).toBeGreaterThanOrEqual(max)
      expect(ticks.length).toBeLessThanOrEqual(10)
    }
  })

  it('degrades to a single tick with no follow-up', () => {
    expect(kmTicks(0)).toEqual([0])
    expect(kmTicks(NaN)).toEqual([0])
  })
})

describe('atRiskAt', () => {
  it('reads the monthly series and reports 0 past the end of follow-up', () => {
    expect(atRiskAt([21, 21, 17, 9], 0)).toBe(21)
    expect(atRiskAt([21, 21, 17, 9], 2)).toBe(17)
    expect(atRiskAt([21, 21, 17, 9], 12)).toBe(0)
  })

  it('returns null when the API sent no series', () => {
    expect(atRiskAt(undefined, 0)).toBeNull()
    expect(atRiskAt([], 0)).toBeNull()
  })
})

describe('formatP', () => {
  it('formats by magnitude', () => {
    expect(formatP(0.00004)).toBe('p < 0.001')
    expect(formatP(0.032)).toBe('p = 0.032')
    expect(formatP(0.41)).toBe('p = 0.41')
  })
})

describe('formatMedian', () => {
  it('shows the median with both CI limits', () => {
    expect(formatMedian({ median: 23, median_ci_lower: 13, median_ci_upper: 31.5 }))
      .toBe('median 23.0 mo (95% CI 13.0–31.5)')
  })

  it('marks a limit that is not estimable', () => {
    expect(formatMedian({ median: 23, median_ci_lower: 13, median_ci_upper: null }))
      .toBe('median 23.0 mo (95% CI 13.0–NE)')
  })

  it('keeps the lower limit when the median itself is not reached', () => {
    expect(formatMedian({ median: null, median_ci_lower: 40, median_ci_upper: null }))
      .toBe('median not reached (95% CI 40.0–NE)')
  })

  it('says not reached without inventing an interval', () => {
    expect(formatMedian({ median: null, median_ci_lower: null, median_ci_upper: null }))
      .toBe('median not reached')
    expect(formatMedian({ median: null })).toBe('median not reached')
  })

  it('omits the CI when the API did not supply one', () => {
    expect(formatMedian({ median: 8 })).toBe('median 8.0 mo')
  })
})

describe('formatRateCI', () => {
  it('appends the interval when present', () => {
    expect(formatRateCI({ pct: 50, ci_low: 25.4, ci_high: 74.6 })).toBe('50.0% (95% CI 25.4–74.6)')
    expect(formatRateCI({ pct: 50, ci_low: null, ci_high: null })).toBe('50.0%')
    expect(formatRateCI({ pct: 50 })).toBe('50.0%')
  })
})

describe('mergeKMCurves — censoring marks', () => {
  const curve = [
    { time: 0, survival: 1 },
    { time: 6, survival: 0.8 },
    { time: 12, survival: 0.5 },
    { time: 20, survival: 0.5 },
  ]

  it('adds a row at each censoring time carrying the curve’s survival there', () => {
    const result = mergeKMCurves([{ key: 'g0', curve, censorTimes: [3, 9, 20] }])
    expect(result.map((r) => r.time)).toEqual([0, 3, 6, 9, 12, 20])
    expect(result.find((r) => r.time === 3)).toEqual({ time: 3, g0: 1, g0_censor: 1 })
    expect(result.find((r) => r.time === 9)).toEqual({ time: 9, g0: 0.8, g0_censor: 0.8 })
    expect(result.find((r) => r.time === 20)).toEqual({ time: 20, g0: 0.5, g0_censor: 0.5 })
    expect(result.find((r) => r.time === 6)).not.toHaveProperty('g0_censor')
  })

  it('puts a mark tied with an event on the lower step', () => {
    // Censored at the same time as an event: still at risk for it, per KM convention.
    const result = mergeKMCurves([{ key: 'g0', curve, censorTimes: [6] }])
    expect(result.find((r) => r.time === 6)).toEqual({ time: 6, g0: 0.8, g0_censor: 0.8 })
  })

  it('marks only the curve that was censored at that time', () => {
    const result = mergeKMCurves([
      { key: 'g0', curve, censorTimes: [9] },
      { key: 'g1', curve: [{ time: 0, survival: 1 }, { time: 12, survival: 0.9 }], censorTimes: [] },
    ])
    expect(result.find((r) => r.time === 9)).toEqual({ time: 9, g0: 0.8, g0_censor: 0.8, g1: 1 })
  })

  it('emits no censor keys when censoring times are absent or withheld', () => {
    for (const censorTimes of [undefined, null]) {
      const result = mergeKMCurves([{ key: 'g0', curve, censorTimes }])
      expect(result).toHaveLength(4)
      expect(result.some((r) => 'g0_censor' in r)).toBe(false)
    }
  })

  it('ignores censoring times for an empty curve', () => {
    expect(mergeKMCurves([{ key: 'g0', curve: [], censorTimes: [3, 9] }])).toEqual([])
  })
})

describe('formatFollowUp', () => {
  it('formats the reverse-KM median, NE when not estimable, nothing when absent', () => {
    expect(formatFollowUp({ median_follow_up: 28.44 })).toBe('median follow-up 28.4 mo')
    expect(formatFollowUp({ median_follow_up: null })).toBe('median follow-up NE')
    expect(formatFollowUp({})).toBeNull()
  })
})

describe('formatRMST', () => {
  it('always states the horizon', () => {
    expect(formatRMST({ tau: 35, value: 23.29, ci_lower: 17.75, ci_upper: 28.83 }))
      .toBe('RMST 23.3 mo (95% CI 17.8–28.8; τ = 35.0 mo)')
    expect(formatRMST({ tau: 24, value: 24, ci_lower: null, ci_upper: null }))
      .toBe('RMST 24.0 mo (τ = 24.0 mo)')
  })

  it('returns null when the API sent none', () => {
    expect(formatRMST(null)).toBeNull()
    expect(formatRMST(undefined)).toBeNull()
  })
})

describe('formatRMSTDifference', () => {
  const diff = (difference: number, ci_low: number | null, ci_high: number | null) =>
    ({ tau: 23, comparison: 0, reference: 0, difference, ci_low, ci_high })

  it('signs the difference and both limits', () => {
    expect(formatRMSTDifference(diff(9.24, 5.17, 13.31))).toBe('+9.2 mo (+5.2 to +13.3)')
    expect(formatRMSTDifference(diff(-3.12, -7.08, 0.84))).toBe('−3.1 mo (−7.1 to +0.8)')
  })

  it('does not sign a value that rounds to zero', () => {
    expect(formatRMSTDifference(diff(-0.04, -2.5, 2.42))).toBe('0.0 mo (−2.5 to +2.4)')
  })

  it('omits the interval when it is not estimable', () => {
    expect(formatRMSTDifference(diff(0, null, null))).toBe('0.0 mo')
  })
})
