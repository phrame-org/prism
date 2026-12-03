import { useState, useMemo } from 'react'
import type { MetricsResponse } from '../../types'
import KMGroupChart from './KMGroupChart'

type DORData = NonNullable<MetricsResponse['dor']>
type LineKey = 'first_line' | 'second_line'

interface Props {
  data: DORData
}

const LINE_CONFIG: { key: LineKey; label: string; color: string }[] = [
  { key: 'first_line',  label: '1st Line', color: '#0d9488' },
  { key: 'second_line', label: '2nd Line', color: '#7c3aed' },
]

export default function DurationOfResponse({ data }: Props) {
  const [activeLine, setActiveLine] = useState<LineKey>('first_line')

  const line   = data[activeLine]
  const config = LINE_CONFIG.find((c) => c.key === activeLine)!

  const toggleClass = (active: boolean) =>
    `px-4 py-1.5 text-xs rounded-md font-semibold transition-colors ${
      active ? 'bg-white text-gray-900 shadow-sm' : 'text-gray-500 hover:text-gray-700'
    }`

  const lines  = useMemo(() => (line ? [{ label: config.label, ...line }] : []), [line, config.label])
  const colors = useMemo(() => [config.color], [config.color])

  return (
    <div>
      {/* Line toggle */}
      <div className="flex gap-1 rounded-lg border border-gray-200 p-0.5 bg-gray-50 w-fit mb-4">
        {LINE_CONFIG.map(({ key, label }) => (
          <button key={key} onClick={() => setActiveLine(key)} className={toggleClass(activeLine === key)}>
            {label}
          </button>
        ))}
      </div>

      <KMGroupChart
        lines={lines}
        colors={colors}
        xLabel="Months from line start (responders)"
        yLabel="Probability of ongoing response"
      />

      <p className="text-xs text-gray-400 mt-2">
        DOR: 1L/2L start → next treatment or death, among responders.
        Stable disease / progression excluded. Shaded band = 95% CI.
      </p>
    </div>
  )
}
