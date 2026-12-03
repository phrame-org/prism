import { cloneElement, type ReactElement } from 'react'
import { render, screen, within } from '@testing-library/react'
import userEvent from '@testing-library/user-event'
import { describe, expect, it, vi } from 'vitest'
import KMGroupChart from '../KMGroupChart'
import KMCompare from '../compare/KMCompare'
import { DOR_OPTIONS, SURVIVAL_OPTIONS } from '../compare/kmOptions'
import { HazardRatioTable } from '../kmStats'
import type {
  CohortSeries, CohortSurvivalComparison, HazardRatio, MetricsResponse, SubgroupSurvivalLine, SurvivalLine,
} from '../../../types'

vi.mock('recharts', async (importOriginal) => {
  const actual = await importOriginal<typeof import('recharts')>()
  return {
    ...actual,
    ResponsiveContainer: ({ children }: { children: ReactElement<{ width: number; height: number }> }) =>
      cloneElement(children, { width: 800, height: 340 }),
  }
})

/** 40 patients, 12 events, 5 distinct censoring times. */
const base: SurvivalLine = {
  n: 40, events: 12, median: 30, median_ci_lower: 22, median_ci_upper: null,
  low_events: false, min_events: 10,
  at_risk_monthly: Array.from({ length: 37 }, (_, m) => 40 - m),
  censor_times: [4, 9, 12, 20, 36], max_censor_marks: 100,
  median_follow_up: 28.4,
  rmst: { tau: 36, value: 27.13, ci_lower: 23.9, ci_upper: 30.36 },
  curve: [
    { time: 0,  survival: 1,    at_risk: 40, ci_lower: 1,    ci_upper: 1 },
    { time: 12, survival: 0.8,  at_risk: 30, ci_lower: 0.66, ci_upper: 0.89 },
    { time: 30, survival: 0.5,  at_risk: 12, ci_lower: 0.31, ci_upper: 0.66 },
    { time: 36, survival: 0.5,  at_risk: 4,  ci_lower: 0.31, ci_upper: 0.66 },
  ],
}
const labelled = (label: string, over: Partial<SurvivalLine> = {}): SubgroupSurvivalLine =>
  ({ label, ...base, ...over })

const ticks = (container: HTMLElement) => container.querySelectorAll('.km-censor-tick')

describe('KMGroupChart — censoring tick marks', () => {
  it('draws one tick per distinct censoring time, in the curve’s colour', () => {
    const { container } = render(
      <KMGroupChart lines={[labelled('A'), labelled('B', { censor_times: [6, 18] })]} colors={['#111111', '#222222']} />
    )
    expect(ticks(container)).toHaveLength(7)
    expect(container.querySelectorAll('.km-censor-tick[stroke="#111111"]')).toHaveLength(5)
    expect(container.querySelectorAll('.km-censor-tick[stroke="#222222"]')).toHaveLength(2)
    expect(screen.getByText('censored')).toBeInTheDocument()
  })

  it('places each tick on the curve: at the survival value the step holds there', () => {
    const { container } = render(<KMGroupChart lines={[labelled('A', { censor_times: [4, 20] })]} />)
    const [early, late] = [...ticks(container)]
    const mid = (el: Element) => (Number(el.getAttribute('y1')) + Number(el.getAttribute('y2'))) / 2
    // t = 4 sits on S = 1.0, t = 20 on S = 0.8 — lower on screen (larger y)
    expect(mid(late)).toBeGreaterThan(mid(early))
    expect(Number(late.getAttribute('x1'))).toBeGreaterThan(Number(early.getAttribute('x1')))
    expect(early.getAttribute('x1')).toBe(early.getAttribute('x2'))       // vertical
    // The 0.8 step is 20% of the way down the plot; the tick straddles the curve there
    const curveTop = mid(early)
    const plotHeight = (mid(late) - curveTop) / 0.2
    expect(plotHeight).toBeGreaterThan(200)
  })

  it('keeps the curve and its band unchanged when ticks are added', () => {
    const withMarks = render(<KMGroupChart lines={[labelled('A')]} />)
    const without = render(<KMGroupChart lines={[labelled('A', { censor_times: undefined })]} />)
    expect(ticks(without.container)).toHaveLength(0)
    expect(without.container.querySelectorAll('.recharts-line-curve')).toHaveLength(1)
    // Extra rows at censoring times add vertices on flat steps, never a different level
    const ys = (c: HTMLElement) => new Set(
      (c.querySelector('.recharts-line-curve')!.getAttribute('d')!.match(/[\d.]+,[\d.]+/g) ?? [])
        .map((pair) => Number(pair.split(',')[1]).toFixed(2))
    )
    expect(ys(withMarks.container)).toEqual(ys(without.container))
  })

  it('draws no ticks and no legend key when nobody was censored', () => {
    const { container } = render(<KMGroupChart lines={[labelled('A', { censor_times: [] })]} />)
    expect(ticks(container)).toHaveLength(0)
    expect(screen.queryByText('censored')).not.toBeInTheDocument()
    expect(screen.queryByText(/Censoring marks are not drawn/)).not.toBeInTheDocument()
  })

  it('withholds the marks on a large cohort and says why', () => {
    const { container } = render(
      <KMGroupChart lines={[labelled('All patients', { n: 900, censor_times: null })]} />
    )
    expect(ticks(container)).toHaveLength(0)
    expect(screen.queryByText('censored')).not.toBeInTheDocument()
    expect(screen.getByText(/Censoring marks are not drawn: All patients has more than 100 distinct censoring times/))
      .toBeInTheDocument()
  })

  it('is all-or-nothing: no curve gets ticks when any curve’s are withheld', () => {
    // Ticks on the small cohort only would read as "the big one had no censoring".
    const { container } = render(
      <KMGroupChart lines={[labelled('Small'), labelled('Big', { n: 900, censor_times: null })]} />
    )
    expect(ticks(container)).toHaveLength(0)
    expect(screen.getByText(/Censoring marks are not drawn: Big has more than 100/)).toBeInTheDocument()
  })

  it('stays silent for an API response that predates censoring times', () => {
    const { container } = render(
      <KMGroupChart lines={[labelled('A', { censor_times: undefined, max_censor_marks: undefined })]} />
    )
    expect(ticks(container)).toHaveLength(0)
    expect(screen.queryByText(/Censoring marks/)).not.toBeInTheDocument()
  })
})

describe('KMGroupChart — median follow-up and RMST in the legend', () => {
  it('shows both next to n, events and the median, with the RMST horizon', () => {
    render(<KMGroupChart lines={[labelled('A')]} />)
    expect(screen.getByText(/n=40 · 12 events · median 30\.0 mo/)).toBeInTheDocument()
    expect(screen.getByText(/median follow-up 28\.4 mo/)).toBeInTheDocument()
    expect(screen.getByText(/RMST 27\.1 mo \(95% CI 23\.9–30\.4; τ = 36\.0 mo\)/)).toBeInTheDocument()
  })

  it('explains both statistics on hover', () => {
    render(<KMGroupChart lines={[labelled('A')]} />)
    expect(screen.getByText(/median follow-up 28\.4 mo/)).toHaveAttribute('title', expect.stringMatching(/Reverse Kaplan-Meier/))
    expect(screen.getByText(/RMST 27\.1 mo/)).toHaveAttribute('title', expect.stringMatching(/area under the curve up to τ/))
  })

  it('says NE when follow-up is not estimable and drops an unestimable RMST interval', () => {
    render(<KMGroupChart lines={[labelled('A', {
      median_follow_up: null, rmst: { tau: 24, value: 24, ci_lower: null, ci_upper: null },
    })]} />)
    expect(screen.getByText(/median follow-up NE/)).toBeInTheDocument()
    expect(screen.getByText(/RMST 24\.0 mo \(τ = 24\.0 mo\)/)).toBeInTheDocument()
  })

  it('gives each curve its own horizon', () => {
    render(<KMGroupChart lines={[
      labelled('Long'),
      labelled('Short', { rmst: { tau: 12, value: 10.5, ci_lower: 9, ci_upper: 12 } }),
    ]} />)
    expect(screen.getByText(/τ = 36\.0 mo/)).toBeInTheDocument()
    expect(screen.getByText(/RMST 10\.5 mo \(95% CI 9\.0–12\.0; τ = 12\.0 mo\)/)).toBeInTheDocument()
  })

  it('omits both when the API did not send them', () => {
    render(<KMGroupChart lines={[labelled('A', { median_follow_up: undefined, rmst: undefined })]} />)
    expect(screen.queryByText(/follow-up/)).not.toBeInTheDocument()
    expect(screen.queryByText(/RMST/)).not.toBeInTheDocument()
  })
})

const hr = (over: Partial<HazardRatio> = {}): HazardRatio => ({
  hr: 1.84, ci_low: 1.12, ci_high: 3.02, p_value: 0.0158,
  n_comparison: 60, events_comparison: 25, n_reference: 60, events_reference: 15,
  low_events: false, min_events: 10,
  rmst: { tau: 23, comparison: 8.67, reference: 17.91, difference: -9.24, ci_low: -13.31, ci_high: -5.17 },
  ...over,
})

describe('HazardRatioTable — RMST difference column', () => {
  it('shows the difference with its CI and horizon', () => {
    render(<HazardRatioTable title="T" rows={[{ label: 'OS', stat: hr() }]} />)
    expect(screen.getByRole('columnheader', { name: 'RMST difference (95% CI)' })).toBeInTheDocument()
    const row = screen.getByRole('row', { name: /OS/ })
    expect(row).toHaveTextContent('−9.2 mo (−13.3 to −5.2)')
    expect(row).toHaveTextContent('τ = 23.0 mo')
    expect(row).toHaveTextContent('1.84 (1.12–3.02)')            // HR column still there
    expect(screen.getByText(/τ is the shorter of the two groups’ follow-up/)).toBeInTheDocument()
  })

  it('shows each row’s own horizon', () => {
    render(<HazardRatioTable title="T" rows={[
      { label: 'OS', stat: hr() },
      { label: 'PFS', stat: hr({ rmst: { tau: 18.5, comparison: 9, reference: 8, difference: 1, ci_low: -2, ci_high: 4 } }) },
    ]} />)
    expect(screen.getByRole('row', { name: /PFS/ })).toHaveTextContent('+1.0 mo (−2.0 to +4.0)')
    expect(screen.getByRole('row', { name: /PFS/ })).toHaveTextContent('τ = 18.5 mo')
  })

  it('spans the not-estimable message across the extra column', () => {
    render(<HazardRatioTable title="T" rows={[{ label: 'OS', stat: hr() }, { label: 'EFS', stat: null }]} />)
    const cell = within(screen.getByRole('row', { name: /EFS/ })).getByText(/not estimable/)
    expect(cell).toHaveAttribute('colspan', '4')
  })

  it('marks a row whose RMST difference is missing rather than leaving a gap', () => {
    render(<HazardRatioTable title="T" rows={[
      { label: 'OS', stat: hr() }, { label: 'PFS', stat: hr({ rmst: null }) },
    ]} />)
    expect(within(screen.getByRole('row', { name: /PFS/ })).getAllByRole('cell')).toHaveLength(5)
    expect(screen.getByRole('row', { name: /PFS/ })).toHaveTextContent('—')
  })

  it('has no RMST column for an API response without it', () => {
    render(<HazardRatioTable title="T" rows={[
      { label: 'OS', stat: hr({ rmst: undefined }) }, { label: 'EFS', stat: null },
    ]} />)
    expect(screen.queryByRole('columnheader', { name: /RMST/ })).not.toBeInTheDocument()
    expect(screen.queryByText(/RMST difference:/)).not.toBeInTheDocument()
    expect(within(screen.getByRole('row', { name: /EFS/ })).getByText(/not estimable/)).toHaveAttribute('colspan', '3')
  })
})

const metrics = (line: SurvivalLine): MetricsResponse => ({
  cohort: { count: line.n },
  survival: { os: line, pfs: line, efs: line },
  dor: { first_line: line, second_line: line },
}) as unknown as MetricsResponse

const test = (key: string, over: Partial<CohortSurvivalComparison> = {}): CohortSurvivalComparison => ({
  key, overlap: 0, not_comparable: [],
  os: hr(), pfs: hr({ hr: 0.9, ci_low: 0.6, ci_high: 1.35, p_value: 0.61 }), efs: null,
  ...over,
})

const cohortSeries = (tests: (CohortSurvivalComparison | null)[]): CohortSeries[] => [
  { key: 'primary', label: 'Stage I', color: '#0d9488', metrics: metrics(base), loading: false },
  ...tests.map((t, i) => ({
    key: `saved:${i + 1}`, label: `Saved ${i + 1}`, color: '#2563eb', metrics: metrics(base), loading: false,
    vsPrimary: t,
  })),
]

/** The "not tested" list item for a cohort (its label also appears in the legend and at-risk table). */
const reasonFor = (label: string): HTMLElement =>
  screen.getAllByText(label).map((el) => el.closest('li')).find((li) => li !== null)!

describe('KMCompare — tests between saved cohorts', () => {
  it('tests each disjoint saved cohort against the primary cohort for the selected endpoint', async () => {
    const user = userEvent.setup()
    render(<KMCompare series={cohortSeries([test('saved:1'), test('saved:2', { os: hr({ hr: 0.5, ci_low: 0.3, ci_high: 0.84 }) })])} options={SURVIVAL_OPTIONS} />)

    expect(screen.getByText('Saved cohorts vs. Stage I (reference)')).toBeInTheDocument()
    expect(screen.getByRole('row', { name: /Saved 1 vs\. Stage I/ })).toHaveTextContent('1.84 (1.12–3.02)')
    expect(screen.getByRole('row', { name: /Saved 1 vs\. Stage I/ })).toHaveTextContent('−9.2 mo (−13.3 to −5.2)')
    expect(screen.getByRole('row', { name: /Saved 2 vs\. Stage I/ })).toHaveTextContent('0.50 (0.30–0.84)')
    expect(screen.getByText(/Exploratory, unadjusted comparison/)).toBeInTheDocument()

    await user.click(screen.getByRole('button', { name: 'PFS' }))
    expect(screen.getByRole('row', { name: /Saved 1 vs\. Stage I/ })).toHaveTextContent('0.90 (0.60–1.35)')
    await user.click(screen.getByRole('button', { name: 'EFS' }))
    expect(screen.getByRole('row', { name: /Saved 1 vs\. Stage I/ })).toHaveTextContent('not estimable')
  })

  it('withholds the test for overlapping cohorts and gives the number of shared patients', () => {
    render(<KMCompare
      series={cohortSeries([test('saved:1', { overlap: 1234, os: null, pfs: null, efs: null })])}
      options={SURVIVAL_OPTIONS}
    />)
    expect(screen.getByText('Not tested against Stage I')).toBeInTheDocument()
    const reason = reasonFor('Saved 1')
    expect(reason).toHaveTextContent('1,234 patients are in both cohorts')
    expect(reason).toHaveTextContent('need two separate groups of patients')
    expect(screen.queryByText('HR (95% CI)')).not.toBeInTheDocument()
  })

  it('uses the singular for one shared patient', () => {
    render(<KMCompare
      series={cohortSeries([test('saved:1', { overlap: 1, os: null, pfs: null, efs: null })])}
      options={SURVIVAL_OPTIONS}
    />)
    expect(reasonFor('Saved 1')).toHaveTextContent('1 patient is in both cohorts')
  })

  it('withholds the test for cohorts defined after treatment start', () => {
    render(<KMCompare
      series={cohortSeries([test('saved:1', {
        not_comparable: ['second-line therapy', 'stem cell transplant'], os: null, pfs: null, efs: null,
      })])}
      options={SURVIVAL_OPTIONS}
    />)
    const reason = reasonFor('Saved 1')
    expect(reason).toHaveTextContent('selected on second-line therapy, stem cell transplant, which happen after treatment starts')
    expect(reason).toHaveTextContent('immortal-time bias')
    expect(reason).not.toHaveTextContent('in both cohorts')
  })

  it('shows tested and withheld cohorts side by side', () => {
    render(<KMCompare
      series={cohortSeries([test('saved:1'), test('saved:2', { overlap: 7, os: null, pfs: null, efs: null })])}
      options={SURVIVAL_OPTIONS}
    />)
    expect(screen.getByRole('row', { name: /Saved 1 vs\. Stage I/ })).toBeInTheDocument()
    expect(screen.queryByRole('row', { name: /Saved 2 vs\. Stage I/ })).not.toBeInTheDocument()
    expect(reasonFor('Saved 2')).toHaveTextContent('7 patients are in both cohorts')
  })

  it('shows nothing until the tests have loaded', () => {
    render(<KMCompare series={cohortSeries([null, null])} options={SURVIVAL_OPTIONS} />)
    expect(screen.queryByText(/Saved cohorts vs\./)).not.toBeInTheDocument()
    expect(screen.queryByText(/Not tested/)).not.toBeInTheDocument()
  })

  it('attaches no from-baseline test to curves on a different clock', () => {
    // Duration of response starts at response, not first-line start.
    render(<KMCompare series={cohortSeries([test('saved:1')])} options={DOR_OPTIONS} />)
    expect(screen.queryByText(/Saved cohorts vs\./)).not.toBeInTheDocument()
    expect(screen.queryByText('HR (95% CI)')).not.toBeInTheDocument()
  })
})
