import { useState } from 'react'
import CohortPanel from './components/CohortPanel'
import Dashboard from './components/Dashboard'
import LoginPage from './components/Auth/LoginPage'
import ResetPasswordPage from './components/Auth/ResetPasswordPage'
import { useAnalytics } from './hooks/useAnalytics'
import { useAuth } from './hooks/useAuth'
import type { AuthState } from './hooks/useAuth'
import { useCohortComparison } from './hooks/useCohortComparison'
import { useCohortSurvivalTests } from './hooks/useCohortSurvivalTests'
import type { CohortFilters, SavedCohort } from './types'
import { buildSeries, MAX_COMPARE_COHORTS, testsForCurves } from './utils/cohortCompare'

function getResetToken(): string | null {
  return new URLSearchParams(window.location.search).get('token')
}

export default function App() {
  const auth = useAuth()
  const resetToken = getResetToken()

  if (auth.loading) {
    return (
      <div className="min-h-screen bg-slate-900 flex items-center justify-center">
        <div className="w-8 h-8 border-2 border-teal-500 border-t-transparent rounded-full animate-spin" />
      </div>
    )
  }

  if (resetToken && !auth.user) {
    return <ResetPasswordPage token={resetToken} onSuccess={auth.setUser} />
  }

  if (!auth.user) {
    return <LoginPage auth={auth} />
  }

  return <AuthenticatedApp auth={auth} />
}

function AuthenticatedApp({ auth }: { auth: AuthState }) {
  const { filters, settings, metrics, metricsFilters, loading, error, updateFilter, clearFilters, setFilters } = useAnalytics()
  const [activeSavedCohortId, setActiveSavedCohortId] = useState<number | null>(null)
  const [activeCohortName, setActiveCohortName] = useState<string | null>(null)
  const [cohortDirty, setCohortDirty] = useState(false)
  const [compareCohorts, setCompareCohorts] = useState<SavedCohort[]>([])
  const { comparisons } = useCohortComparison(compareCohorts)
  const survivalTests = useCohortSurvivalTests(filters, compareCohorts)

  const primaryLabel = activeCohortName
    ? (cohortDirty ? `${activeCohortName} (modified)` : activeCohortName)
    : 'Current cohort'
  const series = buildSeries(
    { label: primaryLabel, metrics },
    comparisons.map(c => ({ id: c.cohort.id, label: c.cohort.name, metrics: c.metrics, loading: c.loading })),
    testsForCurves(survivalTests, metricsFilters, filters),
  )

  function handleToggleCompare(cohort: SavedCohort) {
    setCompareCohorts(prev => {
      if (prev.some(c => c.id === cohort.id)) return prev.filter(c => c.id !== cohort.id)
      if (prev.length >= MAX_COMPARE_COHORTS) return prev
      return [...prev, cohort]
    })
  }

  function handleRenameCohort(cohortId: number, name: string) {
    setCompareCohorts(prev => prev.map(c => c.id === cohortId ? { ...c, name } : c))
    if (cohortId === activeSavedCohortId) setActiveCohortName(name)
  }

  function handleLoadCohort(f: CohortFilters, cohortId?: number, cohortName?: string) {
    setFilters(f)
    setActiveSavedCohortId(cohortId ?? null)
    setActiveCohortName(cohortName ?? null)
    setCohortDirty(false)
    // The loaded cohort is now the primary series; don't plot it twice.
    if (cohortId != null) setCompareCohorts(prev => prev.filter(c => c.id !== cohortId))
  }

  function handleUpdateFilter<K extends keyof CohortFilters>(key: K, val: CohortFilters[K]) {
    if (activeSavedCohortId !== null) setCohortDirty(true)
    if (key === 'disease') {
      const disease = val as CohortFilters['disease']
      setFilters(prev => ({
        ...prev,
        disease,
        stage: undefined,
        cytogenetic_markers: undefined,
        high_risk_cytogenetics: undefined,
        tp53_disruption: undefined,
        refractory_status: undefined,
        has_sct: undefined,
        meets_crab: undefined,
        has_bone_lesions: undefined,
        plasma_cell_leukemia: undefined,
        mrd_status: undefined,
        er_status: undefined,
        her2_status: undefined,
        tnbc_status: undefined,
      }))
      return
    }
    updateFilter(key, val)
  }

  function handleClearFilters() {
    setActiveSavedCohortId(null)
    setActiveCohortName(null)
    setCohortDirty(false)
    clearFilters()
  }

  function handleDeleteCohort(cohortId: number) {
    setCompareCohorts(prev => prev.filter(c => c.id !== cohortId))
    if (cohortId !== activeSavedCohortId) return
    setActiveSavedCohortId(null)
    setActiveCohortName(null)
    setCohortDirty(false)
  }

  return (
    <div className="flex h-screen bg-gray-50 overflow-hidden">
      <CohortPanel
        filters={filters}
        settings={settings}
        onUpdate={handleUpdateFilter}
        onClear={handleClearFilters}
        cohortCount={metrics?.cohort.count ?? 0}
        onLoadCohort={handleLoadCohort}
        onDeleteCohort={handleDeleteCohort}
        activeCohortName={activeCohortName}
        activeCohortId={activeSavedCohortId}
        cohortDirty={cohortDirty}
        compareCohorts={compareCohorts}
        series={series}
        onToggleCompare={handleToggleCompare}
        onRenameCohort={handleRenameCohort}
        onClearCompare={() => setCompareCohorts([])}
      />
      <main className="flex-1 overflow-y-auto">
        {error && (
          <div role="alert" className="border-b border-red-200 bg-red-50 px-6 py-3 text-sm text-red-700">
            {error} Please refresh to try again.
          </div>
        )}
        <Dashboard
          metrics={metrics}
          series={series}
          loading={loading}
          disease={filters.disease ?? 'Multiple Myeloma'}
          user={auth.user!}
          onLogout={auth.logout}
          activeSavedCohortId={activeSavedCohortId}
          filters={filters}
        />
      </main>
    </div>
  )
}
