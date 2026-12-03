import type { MetricsResponse } from '../../types'
import KMGroupChart from './KMGroupChart'
import { HazardRatioTable, PValueBadge, ThinDataWarning } from './kmStats'
import { formatRateCI } from '../../utils/kmChartUtils'

type Pod24Data = NonNullable<MetricsResponse['pod24']>

interface Props {
  data: Pod24Data
}

export default function Pod24({ data }: Props) {
  if (!data) {
    return (
      <div className="flex items-center justify-center h-32 text-gray-400 text-sm">
        No data available
      </div>
    )
  }

  const evaluable = data.groups.filter((g) => g.key !== 'unevaluable')
  const unevaluable = data.groups.find((g) => g.key === 'unevaluable')

  return (
    <div>
      {/* Group counts */}
      <div className="flex flex-wrap gap-4 mb-4">
        {evaluable.map((g) => (
          <div
            key={g.key}
            className="rounded-lg border border-gray-200 bg-white px-4 py-3 shadow-sm min-w-[140px]"
          >
            <div className="text-xs font-medium text-gray-500 mb-1">{g.label}</div>
            <div className="text-2xl font-bold text-gray-900">{g.count.toLocaleString()}</div>
            <div className="text-xs text-gray-400">{g.pct.toFixed(1)}% of cohort</div>
          </div>
        ))}
        {unevaluable && (
          <div className="rounded-lg border border-dashed border-gray-200 px-4 py-3 min-w-[140px]">
            <div className="text-xs font-medium text-gray-400 mb-1">{unevaluable.label}</div>
            <div className="text-2xl font-bold text-gray-400">{unevaluable.count.toLocaleString()}</div>
          </div>
        )}
        <div className="flex items-center">
          <PValueBadge p={data.os_p} />
        </div>
      </div>

      {data.pod24_rate && data.pod24_rate.n > 0 && (
        <p className="text-xs text-gray-600 mb-3">
          POD24 rate (Kaplan-Meier estimate at {data.window_months} months):{' '}
          <span className="font-semibold">{formatRateCI(data.pod24_rate)}</span>
          {' · '}{data.pod24_rate.count} {data.pod24_rate.count === 1 ? 'event' : 'events'} among{' '}
          {data.pod24_rate.n} patients with follow-up
        </p>
      )}
      {data.pod24_rate?.low_n && (
        <ThinDataWarning>
          <span className="font-semibold">Too few events for a firm rate.</span> Only{' '}
          {data.pod24_rate.count} POD24 {data.pod24_rate.count === 1 ? 'event' : 'events'} among{' '}
          {data.pod24_rate.n} patients — read the rate with its confidence interval.
        </ThinDataWarning>
      )}

      <KMGroupChart lines={data.os} xLabel="Months from 24-month landmark" followUpFrom="from the landmark" />

      <HazardRatioTable
        title="Overall survival from the landmark"
        rows={(data.os_hr ?? []).map((r) => ({ label: `${r.comparison} vs ${r.reference}`, stat: r }))}
      />

      <p className="text-xs text-gray-400 mt-2">
        POD24 = progression (or death, or start of next-line therapy as a progression surrogate)
        within {data.window_months} months of first-line treatment start. Clock starts at
        first-line treatment start. Patients censored before {data.window_months} months with no
        event are unevaluable for the split, but stay in the Kaplan-Meier rate until they are
        censored. Overall survival is compared from the {data.landmark_months}-month
        landmark — only patients alive and in follow-up at {data.landmark_months} months are
        included, because the no-POD24 group cannot by definition have deaths before that point
        and a comparison from time zero would measure the classification rule rather than
        survival. Legend n = patients in the landmark analysis.
      </p>
    </div>
  )
}
