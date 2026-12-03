import { useState } from 'react'
import type { CohortSeries, MetricsResponse, SurvivalLine } from '../../../types'
import KMGroupChart from '../KMGroupChart'
import { HazardRatioTable } from '../kmStats'
import SegmentedToggle from '../../ui/SegmentedToggle'

export interface KMOption {
  key: string
  label: string
  pick: (m: MetricsResponse) => SurvivalLine | undefined | null
  xLabel?: string
  /**
   * Endpoint of the saved-cohort survival test that matches this curve. Only
   * set for curves the comparison endpoint covers (OS / PFS / EFS from
   * first-line start); other options show the overlay without a test.
   */
  test?: 'os' | 'pfs' | 'efs'
}

interface Props {
  series: CohortSeries[]
  /** Metrics to choose between (OS/PFS/EFS, 1L/2L…); a single option hides the toggle. */
  options: KMOption[]
  xLabel?: string
  yLabel?: string
  footnote?: React.ReactNode
}

const EMPTY: SurvivalLine = { curve: [], n: 0, median: null }

const plural = (n: number, one: string, many: string) => (n === 1 ? one : many)

/**
 * Log-rank / hazard ratio of each saved cohort against the primary cohort.
 * A pair the server withheld is listed with the reason instead of a number:
 * cohorts that share patients are not two samples, and cohorts selected on
 * something that happens after treatment starts carry immortal-time bias.
 */
function CohortTests({ series, endpoint }: { series: CohortSeries[]; endpoint: NonNullable<KMOption['test']> }) {
  const [primary, ...others] = series
  const tested = others.flatMap(s => (s.vsPrimary ? [{ label: s.label, test: s.vsPrimary }] : []))
  if (!primary || tested.length === 0) return null

  const comparable = tested.filter(({ test }) => test.overlap === 0 && test.not_comparable.length === 0)
  const withheld = tested.filter(({ test }) => test.overlap > 0 || test.not_comparable.length > 0)

  return (
    <>
      <HazardRatioTable
        title={`Saved cohorts vs. ${primary.label} (reference)`}
        armsLabel="cohort · reference"
        rows={comparable.map(({ label, test }) => ({ label: `${label} vs. ${primary.label}`, stat: test[endpoint] }))}
      />
      {withheld.length > 0 && (
        <div className="mt-4">
          <h4 className="text-xs font-semibold text-gray-700 mb-1">Not tested against {primary.label}</h4>
          <ul className="space-y-1">
            {withheld.map(({ label, test }) => (
              <li key={test.key} className="text-xs text-gray-500">
                <span className="font-medium text-gray-700">{label}</span>
                {test.overlap > 0 && (
                  <> — {test.overlap.toLocaleString()} {plural(test.overlap, 'patient is', 'patients are')} in
                  both cohorts. A log-rank test and hazard ratio need two separate groups of patients;
                  counting the same patient in both would overstate the evidence.</>
                )}
                {test.not_comparable.length > 0 && (
                  <> — selected on {test.not_comparable.join(', ')}, which{' '}
                  {plural(test.not_comparable.length, 'happens', 'happen')} after treatment starts.
                  Patients had to survive long enough to qualify, so a comparison from first-line
                  start would be biased (immortal-time bias).</>
                )}
              </li>
            ))}
          </ul>
        </div>
      )}
    </>
  )
}

/** One Kaplan-Meier line per cohort for the selected metric. */
export default function KMCompare({ series, options, xLabel, yLabel, footnote }: Props) {
  const [active, setActive] = useState<string>(options[0]?.key ?? '')
  const option = options.find(o => o.key === active) ?? options[0]
  if (!option) return null

  const lines = series.map(s => ({
    label: s.label,
    ...((s.metrics && option.pick(s.metrics)) || EMPTY),
  }))
  const colors = series.map(s => s.color)

  return (
    <div>
      {options.length > 1 && (
        <SegmentedToggle options={options} value={option.key} onChange={setActive} />
      )}
      <KMGroupChart lines={lines} colors={colors} xLabel={option.xLabel ?? xLabel} yLabel={yLabel} />
      {footnote && <p className="text-xs text-gray-400 mt-2">{footnote}</p>}
      {option.test && <CohortTests series={series} endpoint={option.test} />}
    </div>
  )
}
