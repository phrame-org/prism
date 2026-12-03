import { useMemo } from 'react'
import type { MetricsResponse } from '../../types'
import KMGroupChart from './KMGroupChart'
import { HazardRatioTable } from './kmStats'

interface Props {
  data: MetricsResponse['survival']
  landmarkMonths?: number
  /** Cohort vs. rest-of-population comparison; shown under the chart when present. */
  comparison?: MetricsResponse['survival_vs_rest']
}

const LINE_CONFIG = [
  { key: 'os',  label: 'OS',  color: '#2563eb' },
  { key: 'pfs', label: 'PFS', color: '#0d9488' },
  { key: 'efs', label: 'EFS', color: '#d97706' },
] as const

const COLORS = LINE_CONFIG.map((c) => c.color)

export default function SurvivalCurves({ data, landmarkMonths, comparison }: Props) {
  // Median follow-up is a property of the cohort, estimated on the OS clock.
  // It is shown once as a caption, not on the OS legend line where it would
  // read as a statistic of that endpoint next to PFS and EFS.
  const lines = useMemo(
    () => (data
      ? LINE_CONFIG.map(({ key, label }) => ({ label, ...data[key], median_follow_up: undefined }))
      : []),
    [data]
  )
  if (!data) return null

  const comparisonTitle = comparison
    ? `This cohort vs. ${comparison.reference_label.replace(/^./, (c) => c.toLowerCase())}`
    : ''

  const hasAny = LINE_CONFIG.some(({ key }) => data[key].curve.length > 1)
  if (!hasAny) {
    return (
      <div className="flex items-center justify-center h-40 text-gray-400 text-sm">
        No data available
      </div>
    )
  }

  return (
    <div>
      {data.os.n > 0 && data.os.events === 0 && (
        <p className="text-xs text-gray-500 mb-3">No deaths were recorded during observed follow-up. Overall survival remains at 100%; the median is not reached.</p>
      )}

      {data.os.median_follow_up !== undefined && (
        <p className="text-xs text-gray-600 mb-3">
          {data.os.median_follow_up != null ? (
            <>Median follow-up <span className="font-semibold">{data.os.median_follow_up.toFixed(1)} mo</span></>
          ) : (
            <>Median follow-up not estimable
              {data.os.min_events != null && <> (fewer than {data.os.min_events} patients censored, or too few to reach the median)</>}
            </>
          )}
          {landmarkMonths != null && <> after the {landmarkMonths}-month landmark</>}
          , reverse Kaplan-Meier on overall survival
        </p>
      )}

      <KMGroupChart
        lines={lines}
        colors={COLORS}
        height={340}
        xLabel={landmarkMonths == null ? 'Months from 1st-line start' : `Months after ${landmarkMonths}-month landmark`}
      />

      <p className="text-xs text-gray-400 mt-2">
        {landmarkMonths != null ? <>
          Overall survival from the {landmarkMonths}-month landmark among patients observed alive beyond that point. Patients without a recorded death are censored at last known contact. Dashed line = 50% (median reference). Shaded bands = 95% CI.
        </> : <>
        <span className="font-medium text-blue-600">OS</span>: 1L start → death. &nbsp;
        <span className="font-medium text-teal-600">PFS</span>: 1L start → first progression (any line) or death. &nbsp;
        <span className="font-medium text-amber-600">EFS</span>: 1L start → treatment change, progression, or death. &nbsp;
        Patients without an event are censored at last known contact. Dashed line = 50% (median reference). Shaded bands = 95% CI.
        </>}
      </p>

      {comparison && landmarkMonths == null && (comparison.not_comparable?.length ?? 0) > 0 && (
        <div className="mt-4">
          <h4 className="text-xs font-semibold text-gray-700 mb-1">{comparisonTitle}</h4>
          <p className="text-xs text-gray-500">
            Not shown. This cohort is selected on {comparison.not_comparable!.join(', ')} — something
            that happens after treatment starts. Its patients had to survive long enough to qualify,
            so comparing them with everyone else from first-line start would overstate their
            survival (immortal-time bias).
          </p>
        </div>
      )}

      {comparison && landmarkMonths == null && !comparison.not_comparable?.length && (
        <HazardRatioTable
          title={comparisonTitle}
          armsLabel="cohort · rest"
          rows={LINE_CONFIG.map(({ key, label }) => ({ label, stat: comparison[key] }))}
        />
      )}
    </div>
  )
}
