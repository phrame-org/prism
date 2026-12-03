import type { RMST, RMSTDifference } from '../types'

type KMPoint = { time: number; survival: number; ci_lower?: number; ci_upper?: number }

/** Last step point at or before `time` — the value a step curve holds there. */
function pointAt(curve: KMPoint[], time: number): KMPoint | undefined {
  for (let i = curve.length - 1; i >= 0; i--) {
    if (curve[i].time <= time) return curve[i]
  }
  return undefined
}

/**
 * Merge multiple Kaplan-Meier curves onto a shared time axis for Recharts.
 *
 * Each input curve is identified by `key`. The output is an array of flat
 * objects `{ time, [key]: survival, [key]_lower, [key]_upper, ... }` covering
 * every distinct time point across all curves, with step-function forward-fill
 * for curves that have no event at a given time, up to their last observed point.
 *
 * CI keys (`${key}_lower` / `${key}_upper`) are emitted only when the source
 * curve points carry `ci_lower` / `ci_upper` fields.
 *
 * When a curve is given `censorTimes`, those times join the shared axis and
 * the row at each one carries `${key}_censor` — the curve's survival at that
 * time, which is where its censoring tick mark belongs. A patient censored at
 * the same time as an event was still at risk for it (KM convention), so the
 * mark sits on the lower step.
 */
export function mergeKMCurves(
  curves: { key: string; curve: KMPoint[]; censorTimes?: readonly number[] | null }[]
): Record<string, number>[] {
  const observedCurves = curves.filter(c => c.curve.length > 0).map(c => ({
    ...c,
    lastTime: Math.max(...c.curve.map(p => p.time)),
    censored: new Set(c.censorTimes ?? []),
  }))
  const allTimes = [
    ...new Set(observedCurves.flatMap((c) => [...c.curve.map((p) => p.time), ...c.censored])),
  ].sort((a, b) => a - b)

  return allTimes.map((time) => {
    const point: Record<string, number> = { time }
    observedCurves.forEach(({ key, curve, lastTime, censored }) => {
      // Do not invent survival for an empty group or extend a shorter group's
      // curve beyond its observed follow-up on the shared time axis.
      if (time > lastTime) return
      const last = pointAt(curve, time)
      point[key] = last ? last.survival : 1.0
      if (last?.ci_lower != null) point[`${key}_lower`] = last.ci_lower
      if (last?.ci_upper != null) point[`${key}_upper`] = last.ci_upper
      if (censored.has(time)) point[`${key}_censor`] = point[key]
    })
    return point
  })
}

const TICK_STEPS = [1, 2, 3, 6, 12, 24, 36, 60, 120]

/**
 * Whole-month x-axis ticks covering [0, maxTime], using a clinically familiar
 * step (1, 3, 6, 12… months). The last tick is >= maxTime so the axis domain
 * can be [0, lastTick] — which lets the number-at-risk table line up with it.
 */
export function kmTicks(maxTime: number, maxTicks = 8): number[] {
  if (!(maxTime > 0)) return [0]
  const step =
    TICK_STEPS.find((s) => maxTime / s <= maxTicks) ??
    Math.ceil(maxTime / maxTicks / 120) * 120
  const last = Math.ceil(maxTime / step) * step
  const ticks: number[] = []
  for (let t = 0; t <= last; t += step) ticks.push(t)
  return ticks
}

/**
 * Number at risk at whole month `t`, from the API's monthly at-risk series.
 * Returns null when the series is absent (table cannot be drawn) and 0 past
 * the end of follow-up.
 */
export function atRiskAt(atRiskMonthly: number[] | undefined, t: number): number | null {
  if (!atRiskMonthly || atRiskMonthly.length === 0) return null
  return atRiskMonthly[t] ?? 0
}

/** p-value as shown on charts: "p < 0.001", "p = 0.032", "p = 0.41". */
export function formatP(p: number): string {
  if (p < 0.001) return 'p < 0.001'
  return p < 0.05 ? `p = ${p.toFixed(3)}` : `p = ${p.toFixed(2)}`
}

/**
 * Median with its 95% CI: "median 23.0 mo (95% CI 13.0–NE)".
 * NE = limit not estimable within follow-up. The CI is omitted when the API
 * did not supply one.
 */
export function formatMedian(line: {
  median: number | null
  median_ci_lower?: number | null
  median_ci_upper?: number | null
}): string {
  const point = line.median != null ? `median ${line.median.toFixed(1)} mo` : 'median not reached'
  const { median_ci_lower: lo, median_ci_upper: hi } = line
  if (lo === undefined && hi === undefined) return point
  if (lo == null && hi == null) return line.median != null ? `${point} (95% CI not estimable)` : point
  const fmt = (v: number | null | undefined) => (v != null ? v.toFixed(1) : 'NE')
  return `${point} (95% CI ${fmt(lo)}–${fmt(hi)})`
}

/**
 * Median follow-up (reverse Kaplan-Meier): "median follow-up 28.4 mo".
 * NE = not estimable — too few patients are censored for the reversed curve
 * to reach 50%. Returns null when the API did not supply the field.
 */
export function formatFollowUp(line: { median_follow_up?: number | null }): string | null {
  if (line.median_follow_up === undefined) return null
  return line.median_follow_up != null
    ? `median follow-up ${line.median_follow_up.toFixed(1)} mo`
    : 'median follow-up NE'
}

/**
 * Restricted mean survival time with its horizon:
 * "RMST 23.3 mo (95% CI 17.8–28.8; τ = 35.0 mo)". The horizon τ is always
 * printed — an RMST means nothing without it. Returns null when absent.
 */
export function formatRMST(rmst: RMST | null | undefined): string | null {
  if (!rmst) return null
  const tau = `τ = ${rmst.tau.toFixed(1)} mo`
  const ci = rmst.ci_lower != null && rmst.ci_upper != null
    ? `95% CI ${rmst.ci_lower.toFixed(1)}–${rmst.ci_upper.toFixed(1)}; `
    : ''
  return `RMST ${rmst.value.toFixed(1)} mo (${ci}${tau})`
}

/** Signed months with a true minus sign: "+9.2", "−3.1", "0.0". */
function signedMonths(v: number): string {
  const fixed = Math.abs(v).toFixed(1)
  if (Number(fixed) === 0) return fixed
  return `${v > 0 ? '+' : '−'}${fixed}`
}

/**
 * RMST difference, comparison minus reference: "+9.2 mo (5.2 to 13.3)".
 * The CI uses "to" because either limit can be negative. The horizon is
 * shown separately by the caller.
 */
export function formatRMSTDifference(d: RMSTDifference): string {
  const point = `${signedMonths(d.difference)} mo`
  if (d.ci_low == null || d.ci_high == null) return point
  return `${point} (${signedMonths(d.ci_low)} to ${signedMonths(d.ci_high)})`
}

/** "50.0% (95% CI 25.4–74.6)"; the CI is omitted when unavailable. */
export function formatRateCI(r: { pct: number; ci_low?: number | null; ci_high?: number | null }): string {
  const point = `${r.pct.toFixed(1)}%`
  if (r.ci_low == null || r.ci_high == null) return point
  return `${point} (95% CI ${r.ci_low.toFixed(1)}–${r.ci_high.toFixed(1)})`
}
