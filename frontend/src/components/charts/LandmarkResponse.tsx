import {
  BarChart,
  Bar,
  XAxis,
  YAxis,
  Tooltip,
  ResponsiveContainer,
  LabelList,
  ErrorBar,
} from 'recharts'
import type { MetricsResponse } from '../../types'
import { formatRateCI } from '../../utils/kmChartUtils'
import { ThinDataWarning } from './kmStats'

type LandmarkResponseData = NonNullable<MetricsResponse['landmark_response']>

interface Props {
  data: LandmarkResponseData
}

export default function LandmarkResponse({ data }: Props) {
  // Skip landmarks with no evaluable patients — a 0-height "0.0%" bar would
  // read as "0% response" rather than "no data".
  const landmarks = (data?.landmarks ?? []).filter((l) => l.evaluable > 0)

  if (!data || landmarks.length === 0) {
    return (
      <div className="flex items-center justify-center h-32 text-gray-400 text-sm">
        No data available
      </div>
    )
  }

  const clockLabel =
    data.clock_start === 'first_line_start_date'
      ? 'first-line treatment start'
      : data.clock_start

  const chartData = landmarks.map((l) => ({
    name: `CR${l.months}`,
    pct: l.pct,
    label: `${l.pct.toFixed(1)}%`,
    // Asymmetric whisker: [distance below, distance above] the bar top
    ...(l.ci_low != null && l.ci_high != null
      ? { ci: [Math.max(0, l.pct - l.ci_low), Math.max(0, l.ci_high - l.pct)] }
      : {}),
  }))
  const hasCI = chartData.some((d) => d.ci)
  const thin = landmarks.filter((l) => l.low_n)

  return (
    <div>
      {thin.length > 0 && (
        <ThinDataWarning>
          <span className="font-semibold">Small denominators.</span>{' '}
          {thin.map((l) => `CR${l.months} (${l.evaluable} evaluable)`).join(', ')}{' '}
          {thin.length === 1 ? 'rests' : 'rest'} on too few patients for a reliable rate — read with the confidence interval.
        </ThinDataWarning>
      )}
      <ResponsiveContainer width="100%" height={240}>
        <BarChart data={chartData} margin={{ top: 16, right: 24, left: 0, bottom: 4 }}>
          <XAxis dataKey="name" tick={{ fontSize: 11 }} />
          <YAxis
            domain={[0, 100]}
            tickFormatter={(v: number) => `${v}%`}
            tick={{ fontSize: 11 }}
          />
          <Tooltip
            contentStyle={{ fontSize: 12 }}
            // eslint-disable-next-line @typescript-eslint/no-explicit-any
            formatter={((v: unknown) => [`${Number(v).toFixed(1)}%`, 'Complete response']) as any}
          />
          <Bar dataKey="pct" fill="#0d9488" radius={[3, 3, 0, 0]}>
            {/* With whiskers the on-bar value label is dropped — it would collide; the values are listed below the chart */}
            {hasCI
              ? <ErrorBar dataKey="ci" width={6} strokeWidth={1.5} stroke="#374151" />
              : <LabelList dataKey="label" position="top" style={{ fontSize: 11, fill: '#374151' }} />}
          </Bar>
        </BarChart>
      </ResponsiveContainer>

      <div className="flex flex-wrap gap-4 mt-2">
        {landmarks.map((l) => (
          <span key={l.months} className="text-xs text-gray-500">
            <span className="font-semibold">CR{l.months}</span>: {l.cr_count}/{l.evaluable} evaluable
            {l.ci_low != null && <> · {formatRateCI(l)}</>}
          </span>
        ))}
      </div>

      <p className="text-xs text-gray-400 mt-2">
        Proportion of evaluable first-line patients in complete response within each landmark
        (months). Clock starts at {clockLabel}. Evaluable = first-line end date
        known, the patient has died (outcome final), or follow-up reaches the landmark.
        {hasCI && ' Whiskers = 95% CI (Wilson).'}
      </p>
    </div>
  )
}
