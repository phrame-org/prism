import { useState } from 'react'
import type { MetricsResponse } from '../../types'
import KMGroupChart from './KMGroupChart'
import LandmarkTable from './LandmarkTable'
import { HazardRatioTable, PValueBadge } from './kmStats'

interface Props {
  data: NonNullable<MetricsResponse['subgroup_survival']>
}

type StratKey   = 'by_stage' | 'by_cytogenetics' | 'by_sct' | 'by_mrd'
type OutcomeKey = 'os' | 'pfs'

const STRAT_CONFIG: { key: StratKey; label: string }[] = [
  { key: 'by_stage',        label: 'ISS Stage' },
  { key: 'by_cytogenetics', label: 'Cytogenetic Risk' },
  { key: 'by_sct',          label: 'SCT Status' },
  { key: 'by_mrd',          label: 'MRD Status' },
]

const OUTCOME_CONFIG: { key: OutcomeKey; label: string }[] = [
  { key: 'os',  label: 'OS' },
  { key: 'pfs', label: 'PFS' },
]

export default function SubgroupSurvival({ data }: Props) {
  const [strat,   setStrat]   = useState<StratKey>('by_stage')
  const [outcome, setOutcome] = useState<OutcomeKey>('os')

  const lines = data[strat][outcome]
  const pValue = outcome === 'os' ? data[strat].os_p : data[strat].pfs_p
  const hazardRatios = (outcome === 'os' ? data[strat].os_hr : data[strat].pfs_hr) ?? []
  const notComparable = data[strat].not_comparable ?? []

  const toggleClass = (active: boolean) =>
    `px-4 py-1.5 text-xs rounded-md font-semibold transition-colors ${
      active ? 'bg-white text-gray-900 shadow-sm' : 'text-gray-500 hover:text-gray-700'
    }`

  return (
    <div>
      {/* Controls */}
      <div className="flex flex-wrap gap-3 mb-4">
        <div className="flex gap-1 rounded-lg border border-gray-200 p-0.5 bg-gray-50 w-fit">
          {STRAT_CONFIG.map(({ key, label }) => (
            <button key={key} onClick={() => setStrat(key)} className={toggleClass(strat === key)}>
              {label}
            </button>
          ))}
        </div>
        <div className="flex gap-1 rounded-lg border border-gray-200 p-0.5 bg-gray-50 w-fit">
          {OUTCOME_CONFIG.map(({ key, label }) => (
            <button key={key} onClick={() => setOutcome(key)} className={toggleClass(outcome === key)}>
              {label}
            </button>
          ))}
        </div>
      </div>

      {lines.length > 0 ? <>
        {outcome === 'os' && lines.every(line => line.events === 0) && (
          <p className="text-xs text-gray-500 mb-3">No deaths were recorded in these groups during observed follow-up. The survival curves overlap at 100%.</p>
        )}
        <KMGroupChart lines={lines} legendExtra={<PValueBadge p={pValue} />} />
      </> : (
        <div className="flex items-center justify-center h-40 text-gray-400 text-sm">
          No data available for this stratification
        </div>
      )}

      <p className="text-xs text-gray-400 mt-2">
        <span className="font-medium">OS</span>: 1L start → death. &nbsp;
        <span className="font-medium">PFS</span>: 1L start → first progression (any line) or death. &nbsp;
        Patients without an event are censored at last known contact. Dashed line = 50%. Shaded bands = 95% CI.
      </p>

      <LandmarkTable lines={lines} />

      {notComparable.length > 0 ? (
        lines.length > 1 && (
          <div className="mt-4">
            <h4 className="text-xs font-semibold text-gray-700 mb-1">Hazard ratios between subgroups</h4>
            <p className="text-xs text-gray-500">
              Not shown. These subgroups are defined by {notComparable.join(', ')} — something
              that happens after treatment starts. Patients had to survive long enough to be
              classified, so a hazard ratio or RMST difference measured from first-line start
              would be biased (immortal-time bias).
            </p>
          </div>
        )
      ) : (
        <HazardRatioTable
          title="Hazard ratios between subgroups"
          rows={hazardRatios.map((r) => ({ label: `${r.comparison} vs ${r.reference}`, stat: r }))}
        />
      )}
    </div>
  )
}
