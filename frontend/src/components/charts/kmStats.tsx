import type { HazardRatio } from '../../types'
import { formatP, formatRMSTDifference } from '../../utils/kmChartUtils'

export function PValueBadge({ p, label = 'log-rank' }: { p: number | null | undefined; label?: string }) {
  if (p == null) return null
  return (
    <span
      title={`${label} test across the groups shown`}
      className="inline-flex items-center rounded-full bg-gray-100 border border-gray-200 px-2.5 py-0.5 text-xs font-medium text-gray-600"
    >
      {formatP(p)}
    </span>
  )
}

/** Amber notice used wherever an estimate rests on too little data. */
export function ThinDataWarning({ children }: { children: React.ReactNode }) {
  return (
    <div
      role="note"
      className="rounded-md border border-amber-200 bg-amber-50 px-3 py-2 text-xs text-amber-800 mb-3"
    >
      {children}
    </div>
  )
}

export interface HazardRatioTableRow {
  /** Row label, e.g. "OS" or "High Risk vs Standard Risk". */
  label: string
  stat: HazardRatio | null | undefined
}

interface TableProps {
  title: string
  rows: HazardRatioTableRow[]
  /** Column heading for the two arms' event counts, e.g. "cohort / rest". */
  armsLabel?: string
}

/**
 * Hazard ratio (95% CI), log-rank p and RMST difference (95% CI, with its
 * horizon τ) for one or more two-group comparisons.
 * Rows that are not computable say so rather than disappearing, and thin
 * comparisons are flagged — the numbers stay visible either way.
 */
export function HazardRatioTable({ title, rows, armsLabel = 'comparison / reference' }: TableProps) {
  if (rows.length === 0) return null
  const anyThin = rows.some((r) => r.stat?.low_events)
  const minEvents = rows.find((r) => r.stat)?.stat?.min_events
  // The column appears only when the API supplied the statistic for some row.
  const showRmst = rows.some((r) => r.stat?.rmst)
  const minAtRisk = rows.find((r) => r.stat?.rmst)?.stat?.rmst?.min_at_risk

  return (
    <div className="mt-4">
      <h4 className="text-xs font-semibold text-gray-700 mb-1">{title}</h4>
      <div className="overflow-x-auto">
        <table className="w-full text-xs border-collapse">
          <thead>
            <tr className="border-b border-gray-200">
              <th className="text-left py-1.5 pr-4 font-semibold text-gray-600">Comparison</th>
              <th className="text-right py-1.5 px-2 font-semibold text-gray-600">Events / n ({armsLabel})</th>
              <th className="text-right py-1.5 px-2 font-semibold text-gray-600">HR (95% CI)</th>
              <th className="text-right py-1.5 px-2 font-semibold text-gray-600">Log-rank p</th>
              {showRmst && (
                <th className="text-right py-1.5 pl-2 font-semibold text-gray-600">RMST difference (95% CI)</th>
              )}
            </tr>
          </thead>
          <tbody>
            {rows.map(({ label, stat }, i) => (
              <tr key={`${label}-${i}`} className="border-b border-gray-100">
                <td className="py-1.5 pr-4 text-gray-700">
                  {label}
                  {stat?.low_events && (
                    <span className="ml-2 rounded bg-amber-100 px-1.5 py-0.5 text-[10px] font-medium text-amber-800">
                      few events
                    </span>
                  )}
                </td>
                {stat ? (
                  <>
                    <td className="text-right py-1.5 px-2 text-gray-600 tabular-nums">
                      {stat.events_comparison}/{stat.n_comparison} · {stat.events_reference}/{stat.n_reference}
                    </td>
                    <td className="text-right py-1.5 px-2 text-gray-800 font-medium tabular-nums">
                      {stat.hr.toFixed(2)} ({stat.ci_low.toFixed(2)}–{stat.ci_high.toFixed(2)})
                    </td>
                    <td className="text-right py-1.5 px-2 text-gray-700 tabular-nums">
                      {formatP(stat.p_value).replace(/^p (= )?/, '')}
                    </td>
                    {showRmst && (
                      <td className="text-right py-1.5 pl-2 text-gray-800 tabular-nums whitespace-nowrap">
                        {stat.rmst ? (
                          <>
                            {formatRMSTDifference(stat.rmst)}
                            <span className="ml-1.5 text-gray-500">τ = {stat.rmst.tau.toFixed(1)} mo</span>
                          </>
                        ) : (
                          <span className="text-gray-400" title="A group has too few patients to support a horizon">
                            not estimable
                          </span>
                        )}
                      </td>
                    )}
                  </>
                ) : (
                  <td colSpan={showRmst ? 4 : 3} className="text-right py-1.5 pl-2 text-gray-400">
                    not estimable — too few events in one group for a finite estimate
                  </td>
                )}
              </tr>
            ))}
          </tbody>
        </table>
      </div>
      <p className="text-xs text-gray-400 mt-1.5">
        Exploratory, unadjusted comparison — not corrected for multiple testing or confounding.
        HR from an unadjusted Cox model with a Wald interval; HR &gt; 1 means higher hazard than the reference.
        {showRmst && (
          <> RMST difference: mean time without the event over the first τ months, comparison minus
          reference (the area between the two curves); positive means longer than the reference.
          τ is the latest time at which both groups still have at least {minAtRisk ?? 'the minimum number of'} patients
          at risk, so it differs between rows. No interval is given when a group has no events before τ.</>
        )}
        {anyThin && minEvents != null && (
          <> Rows marked “few events” have an arm with fewer than {minEvents} events; their hazard
          ratios and RMST differences are unreliable.</>
        )}
      </p>
    </div>
  )
}
