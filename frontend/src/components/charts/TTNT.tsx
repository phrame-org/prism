import { useMemo } from 'react'
import type { MetricsResponse } from '../../types'
import KMGroupChart from './KMGroupChart'

type TTNTData = NonNullable<MetricsResponse['ttnt']>

interface Props {
  data: TTNTData
}

const LINE_CONFIG = [
  { key: 'line_1_to_2', label: '1L → 2L', color: '#0d9488' },
  { key: 'line_2_to_3', label: '2L → 3L', color: '#7c3aed' },
] as const

const COLORS = LINE_CONFIG.map((c) => c.color)

export default function TTNT({ data }: Props) {
  const lines = useMemo(
    () => (data ? LINE_CONFIG.map(({ key, label }) => ({ label, ...data[key] })) : []),
    [data]
  )
  if (!data) return null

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
      <KMGroupChart
        lines={lines}
        colors={COLORS}
        xLabel="Months after end of prior line"
        yLabel="% not yet on next line"
      />

      <p className="text-xs text-gray-400 mt-2">
        Time from end of current line to start of next line. Event = initiation of next therapy.
        Patients without a subsequent line are censored at last contact. Dashed line = 50% (median reference).
        Shaded bands = 95% CI.
      </p>
    </div>
  )
}
