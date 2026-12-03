import { cloneElement, type ReactElement } from 'react'
import { render, screen, within } from '@testing-library/react'
import userEvent from '@testing-library/user-event'
import { describe, expect, it, vi } from 'vitest'
import KMGroupChart from '../KMGroupChart'
import SurvivalCurves from '../SurvivalCurves'
import SubgroupSurvival from '../SubgroupSurvival'
import PathwayOutcomes from '../PathwayOutcomes'
import Pod24 from '../Pod24'
import KMCompare from '../compare/KMCompare'
import { isTestable } from '../../../utils/cohortCompare'
import { DOR_OPTIONS, LANDMARK_OPTIONS, SURVIVAL_OPTIONS } from '../compare/kmOptions'
import { HazardRatioTable } from '../kmStats'
import type {
  CohortSeries, CohortSurvivalComparison, HazardRatio, MetricsResponse, SubgroupSurvivalLine, SurvivalLine,
  SurvivalTests,
} from '../../../types'

vi.mock('recharts', async (importOriginal) => {
  const actual = await importOriginal<typeof import('recharts')>()
  return {
    ...actual,
    ResponsiveContainer: ({ children }: { children: ReactElement<{ width: number; height: number }> }) =>
      cloneElement(children, { width: 800, height: 340 }),
  }
})

/** 40 patients, 12 events, 5 distinct censoring times; on the OS clock (has follow-up). */
const base: SurvivalLine = {
  n: 40, events: 12, median: 30, median_ci_lower: 22, median_ci_upper: null,
  low_events: false, min_events: 10,
  at_risk_monthly: Array.from({ length: 37 }, (_, m) => 40 - m),
  censor_times: [4, 9, 12, 20, 36], max_censor_marks: 100,
  median_follow_up: 28.4,
  curve: [
    { time: 0,  survival: 1,    at_risk: 40, ci_lower: 1,    ci_upper: 1 },
    { time: 12, survival: 0.8,  at_risk: 30, ci_lower: 0.66, ci_upper: 0.89 },
    { time: 30, survival: 0.5,  at_risk: 12, ci_lower: 0.31, ci_upper: 0.66 },
    { time: 36, survival: 0.5,  at_risk: 4,  ci_lower: 0.31, ci_upper: 0.66 },
  ],
}
/** The same curve on a clock that is not overall survival: the API sends no follow-up. */
const nonOs: SurvivalLine = { ...base, median_follow_up: undefined }
const labelled = (label: string, over: Partial<SurvivalLine> = {}): SubgroupSurvivalLine =>
  ({ label, ...base, ...over })

const marks = (container: HTMLElement) => [...container.querySelectorAll('.km-censor-mark')]
/** Centre and arm lengths of a "+" mark, from its upright and cross-bar. */
const geometry = (mark: Element) => {
  const [upright, bar] = [...mark.querySelectorAll('line')]
  const n = (el: Element, attr: string) => Number(el.getAttribute(attr))
  return {
    x: n(upright, 'x1'), y: n(bar, 'y1'),
    uprightIsVertical: n(upright, 'x1') === n(upright, 'x2'),
    barIsHorizontal: n(bar, 'y1') === n(bar, 'y2'),
    height: n(upright, 'y2') - n(upright, 'y1'),
    width: n(bar, 'x2') - n(bar, 'x1'),
    centred: (n(upright, 'y1') + n(upright, 'y2')) / 2 === n(bar, 'y1') &&
      (n(bar, 'x1') + n(bar, 'x2')) / 2 === n(upright, 'x1'),
  }
}

describe('KMGroupChart — censoring marks', () => {
  it('draws one mark per distinct censoring time, in the curve’s colour', () => {
    const { container } = render(
      <KMGroupChart lines={[labelled('A'), labelled('B', { censor_times: [6, 18] })]} colors={['#111111', '#222222']} />
    )
    expect(marks(container)).toHaveLength(7)
    expect(container.querySelectorAll('.km-censor-mark[stroke="#111111"]')).toHaveLength(5)
    expect(container.querySelectorAll('.km-censor-mark[stroke="#222222"]')).toHaveLength(2)
    expect(screen.getByText('censored')).toBeInTheDocument()
  })

  it('draws each mark as a "+": an upright and a cross-bar through the same point', () => {
    const { container } = render(<KMGroupChart lines={[labelled('A', { censor_times: [4] })]} />)
    const g = geometry(marks(container)[0])
    expect(g.uprightIsVertical).toBe(true)
    expect(g.barIsHorizontal).toBe(true)
    expect(g.height).toBe(8)
    expect(g.width).toBe(8)
    expect(g.centred).toBe(true)
  })

  it('keeps a mark tied with an event visible: its cross-bar sticks out of the step’s riser', () => {
    // Censored at t = 12, where the curve drops from 1.0 to 0.8. The upright
    // lies on the vertical riser; the cross-bar extends either side of it.
    const { container } = render(<KMGroupChart lines={[labelled('A', { censor_times: [12] })]} />)
    const g = geometry(marks(container)[0])
    const riserX = (container.querySelector('.recharts-line-curve')!.getAttribute('d')!.match(/[\d.]+,[\d.]+/g) ?? [])
      .map((pair) => Number(pair.split(',')[0]))
    expect(riserX.some((x) => Math.abs(x - g.x) < 0.01)).toBe(true)      // the mark is on the riser
    expect(g.width).toBe(8)                                               // 4 px either side of it
  })

  it('places each mark on the curve: at the survival value the step holds there', () => {
    const { container } = render(<KMGroupChart lines={[labelled('A', { censor_times: [4, 20] })]} />)
    const [early, late] = marks(container).map(geometry)
    // t = 4 sits on S = 1.0, t = 20 on S = 0.8 — lower on screen (larger y), further right
    expect(late.y).toBeGreaterThan(early.y)
    expect(late.x).toBeGreaterThan(early.x)
    expect((late.y - early.y) / 0.2).toBeGreaterThan(200)   // 20% of the plot height
  })

  it('keeps the curve and its band unchanged when marks are added', () => {
    const withMarks = render(<KMGroupChart lines={[labelled('A')]} />)
    const without = render(<KMGroupChart lines={[labelled('A', { censor_times: undefined })]} />)
    expect(marks(without.container)).toHaveLength(0)
    expect(without.container.querySelectorAll('.recharts-line-curve')).toHaveLength(1)
    // Extra rows at censoring times add vertices on flat steps, never a different level
    const ys = (c: HTMLElement) => new Set(
      (c.querySelector('.recharts-line-curve')!.getAttribute('d')!.match(/[\d.]+,[\d.]+/g) ?? [])
        .map((pair) => Number(pair.split(',')[1]).toFixed(2))
    )
    expect(ys(withMarks.container)).toEqual(ys(without.container))
  })

  it('draws no marks and no legend key when nobody was censored', () => {
    const { container } = render(<KMGroupChart lines={[labelled('A', { censor_times: [] })]} />)
    expect(marks(container)).toHaveLength(0)
    expect(screen.queryByText('censored')).not.toBeInTheDocument()
    expect(screen.queryByText(/Censoring marks are not drawn/)).not.toBeInTheDocument()
  })

  it('withholds the marks on a large cohort and says why', () => {
    const { container } = render(
      <KMGroupChart lines={[labelled('All patients', { n: 900, censor_times: null })]} />
    )
    expect(marks(container)).toHaveLength(0)
    expect(screen.queryByText('censored')).not.toBeInTheDocument()
    expect(screen.getByText(/Censoring marks are not drawn: All patients has more than 100 distinct censoring times/))
      .toBeInTheDocument()
  })

  it('is all-or-nothing: no curve gets marks when any curve’s are withheld', () => {
    // Marks on the small cohort only would read as "the big one had no censoring".
    const { container } = render(
      <KMGroupChart lines={[labelled('Small'), labelled('Big', { n: 900, censor_times: null })]} />
    )
    expect(marks(container)).toHaveLength(0)
    expect(screen.getByText(/Censoring marks are not drawn: Big has more than 100/)).toBeInTheDocument()
  })

  it('stays silent for an API response that predates censoring times', () => {
    const { container } = render(
      <KMGroupChart lines={[labelled('A', { censor_times: undefined, max_censor_marks: undefined })]} />
    )
    expect(marks(container)).toHaveLength(0)
    expect(screen.queryByText(/Censoring marks/)).not.toBeInTheDocument()
  })
})

describe('median follow-up — only on the overall-survival clock', () => {
  it('shows it in the legend next to n, events and the median for an OS curve', () => {
    render(<KMGroupChart lines={[labelled('A')]} />)
    expect(screen.getByText(/n=40 · 12 events · median 30\.0 mo/)).toBeInTheDocument()
    const followUp = screen.getByText(/median follow-up 28\.4 mo/)
    expect(followUp).toHaveAttribute('title', expect.stringMatching(/Reverse Kaplan-Meier estimate on overall survival/))
  })

  it('shows nothing for a curve the API sent no follow-up for', () => {
    // EFS, PFS, TTNT and DOR curves: their censoring is not "last known alive".
    render(<KMGroupChart lines={[{ label: 'EFS', ...nonOs }]} />)
    expect(screen.queryByText(/follow-up/)).not.toBeInTheDocument()
  })

  it('says NE, and why, when too few patients are censored', () => {
    render(<KMGroupChart lines={[labelled('A', { median_follow_up: null })]} />)
    expect(screen.getByText(/median follow-up NE/)).toHaveAttribute(
      'title', expect.stringMatching(/fewer than 10 patients censored/))
  })

  it('names the clock on landmark-shifted charts', () => {
    render(<KMGroupChart lines={[labelled('A')]} followUpFrom="from the landmark" />)
    expect(screen.getByText(/median follow-up 28\.4 mo from the landmark/)).toBeInTheDocument()
  })

  it('three-endpoint chart: one cohort-level caption, not a figure on the OS legend line', () => {
    render(<SurvivalCurves data={{ os: base, pfs: nonOs, efs: nonOs }} />)
    const caption = screen.getByText(/reverse Kaplan-Meier on overall survival/)
    expect(caption).toHaveTextContent('Median follow-up 28.4 mo, reverse Kaplan-Meier on overall survival')
    // Not repeated per curve — it would read as a property of OS next to PFS / EFS
    expect(screen.queryByText(/median follow-up/)).not.toBeInTheDocument()
    expect(screen.getAllByText(/n=40 · 12 events/)).toHaveLength(3)
  })

  it('three-endpoint chart: never shows a follow-up figure taken from the EFS or PFS curve', () => {
    // Even if a response carried one (first-line duration on EFS), only OS is read.
    render(<SurvivalCurves data={{ os: base, pfs: { ...base, median_follow_up: 17.3 }, efs: { ...base, median_follow_up: 6.2 } }} />)
    expect(screen.queryByText(/6\.2 mo/)).not.toBeInTheDocument()
    expect(screen.queryByText(/17\.3 mo/)).not.toBeInTheDocument()
    expect(screen.getByText(/reverse Kaplan-Meier on overall survival/)).toHaveTextContent('28.4 mo')
  })

  it('landmark OS chart: the caption says it is measured from the landmark', () => {
    render(<SurvivalCurves landmarkMonths={6} data={{ os: base, pfs: { n: 0, median: null, curve: [] }, efs: { n: 0, median: null, curve: [] } }} />)
    expect(screen.getByText(/reverse Kaplan-Meier on overall survival/))
      .toHaveTextContent('Median follow-up 28.4 mo after the 6-month landmark, reverse Kaplan-Meier on overall survival')
  })

  it('caption says not estimable, with the reason, rather than disappearing', () => {
    render(<SurvivalCurves data={{ os: { ...base, median_follow_up: null }, pfs: nonOs, efs: nonOs }} />)
    expect(screen.getByText(/reverse Kaplan-Meier on overall survival/))
      .toHaveTextContent('Median follow-up not estimable (fewer than 10 patients censored, or too few to reach the median), reverse Kaplan-Meier on overall survival')
  })

  it('no caption when the API sent no follow-up', () => {
    render(<SurvivalCurves data={{ os: nonOs, pfs: nonOs, efs: nonOs }} />)
    expect(screen.queryByText(/follow-up/i)).not.toBeInTheDocument()
  })

  it('POD24: follow-up of each group is labelled as from the landmark', () => {
    render(<Pod24 data={{
      clock_start: 'first_line_start_date', window_months: 24, landmark_months: 24,
      groups: [{ key: 'pod24', label: 'POD24', count: 40, pct: 50 }, { key: 'no_pod24', label: 'No POD24', count: 40, pct: 50 }],
      os: [labelled('POD24'), labelled('No POD24', { median_follow_up: 31 })],
      os_p: 0.2,
    }} />)
    expect(screen.getByText(/median follow-up 28\.4 mo from the landmark/)).toBeInTheDocument()
    expect(screen.getByText(/median follow-up 31\.0 mo from the landmark/)).toBeInTheDocument()
  })
})

describe('RMST is shown only as a difference', () => {
  it('never prints a per-curve RMST in the legend', () => {
    // Each curve would have its own horizon: non-comparable numbers side by side.
    const stale = { ...base, rmst: { tau: 36, value: 27.13, ci_lower: 23.9, ci_upper: 30.36 } } as SurvivalLine
    render(<KMGroupChart lines={[{ label: 'A', ...stale }]} />)
    expect(screen.queryByText(/RMST/)).not.toBeInTheDocument()
    expect(screen.queryByText(/τ/)).not.toBeInTheDocument()
  })

  it('thin-data warning lists RMST differences among what is unreliable', () => {
    render(<KMGroupChart lines={[labelled('Thin', { events: 2, low_events: true })]} />)
    expect(screen.getByRole('note')).toHaveTextContent('medians, comparisons and RMST differences are unreliable')
  })
})

const hr = (over: Partial<HazardRatio> = {}): HazardRatio => ({
  hr: 1.84, ci_low: 1.12, ci_high: 3.02, p_value: 0.0158,
  n_comparison: 60, events_comparison: 25, n_reference: 60, events_reference: 15,
  low_events: false, min_events: 10,
  rmst: { tau: 23, min_at_risk: 10, comparison: 8.67, reference: 17.91, difference: -9.24, ci_low: -13.31, ci_high: -5.17 },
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
  })

  it('explains how the horizon is chosen, with the at-risk threshold', () => {
    render(<HazardRatioTable title="T" rows={[{ label: 'OS', stat: hr() }]} />)
    expect(screen.getByText(/RMST difference:/)).toHaveTextContent(
      /τ is the latest time at which both groups still have at least 10 patients\s+at risk, so it differs between rows/)
    expect(screen.getByText(/RMST difference:/)).toHaveTextContent(/No interval is given when a group has no events before τ/)
  })

  it('shows each row’s own horizon', () => {
    render(<HazardRatioTable title="T" rows={[
      { label: 'OS', stat: hr() },
      { label: 'PFS', stat: hr({ rmst: { tau: 18.5, min_at_risk: 10, comparison: 9, reference: 8, difference: 1, ci_low: -2, ci_high: 4 } }) },
    ]} />)
    expect(screen.getByRole('row', { name: /PFS/ })).toHaveTextContent('+1.0 mo (−2.0 to +4.0)')
    expect(screen.getByRole('row', { name: /PFS/ })).toHaveTextContent('τ = 18.5 mo')
  })

  it('prints the difference without an interval when one is not estimable', () => {
    render(<HazardRatioTable title="T" rows={[
      { label: 'OS', stat: hr({ rmst: { tau: 17, min_at_risk: 10, comparison: 17, reference: 13.2, difference: 3.8, ci_low: null, ci_high: null } }) },
    ]} />)
    const row = screen.getByRole('row', { name: /OS/ })
    expect(row).toHaveTextContent('+3.8 mo')
    expect(row).not.toHaveTextContent(' to ')
  })

  it('spans the not-estimable message across the extra column', () => {
    render(<HazardRatioTable title="T" rows={[{ label: 'OS', stat: hr() }, { label: 'EFS', stat: null }]} />)
    const cell = within(screen.getByRole('row', { name: /EFS/ })).getByText(/not estimable/)
    expect(cell).toHaveAttribute('colspan', '4')
  })

  it('says not estimable for a row whose arms cannot support a horizon', () => {
    // e.g. an arm with fewer than 10 patients: the HR stands, the RMST difference does not
    render(<HazardRatioTable title="T" rows={[
      { label: 'OS', stat: hr() }, { label: 'PFS', stat: hr({ rmst: null }) },
    ]} />)
    const cells = within(screen.getByRole('row', { name: /PFS/ })).getAllByRole('cell')
    expect(cells).toHaveLength(5)
    expect(cells[4]).toHaveTextContent('not estimable')
    expect(cells[2]).toHaveTextContent('1.84 (1.12–3.02)')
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

describe('subgroups defined after treatment start', () => {
  const strat = (over = {}) => ({
    os: [labelled('No SCT'), labelled('SCT')],
    pfs: [labelled('No SCT', nonOs), labelled('SCT', nonOs)],
    os_p: 0.0158, pfs_p: 0.2,
    os_hr: [{ comparison: 'SCT', reference: 'No SCT', ...hr() }],
    pfs_hr: [{ comparison: 'SCT', reference: 'No SCT', ...hr() }],
    ...over,
  })
  const none = { os: [], pfs: [] }
  const data = {
    by_stage: strat(),
    by_cytogenetics: none,
    by_sct: strat({ os_hr: [], pfs_hr: [], not_comparable: ['stem cell transplant'] }),
    by_mrd: strat({ os_hr: [], pfs_hr: [], not_comparable: ['MRD status'] }),
  }

  it('SCT split: explains the immortal-time problem instead of a hazard-ratio table', async () => {
    const user = userEvent.setup()
    render(<SubgroupSurvival data={data} />)
    expect(screen.getByText('HR (95% CI)')).toBeInTheDocument()          // ISS stage keeps its table

    await user.click(screen.getByRole('button', { name: 'SCT Status' }))
    expect(screen.queryByText('HR (95% CI)')).not.toBeInTheDocument()
    expect(screen.queryByRole('columnheader', { name: /RMST/ })).not.toBeInTheDocument()
    const reason = screen.getByText(/These subgroups are defined by stem cell transplant/)
    expect(reason).toHaveTextContent('happens after treatment starts')
    expect(reason).toHaveTextContent('immortal-time bias')
    // The curves and the overall p-value badge are untouched
    expect(screen.getByText('p = 0.016')).toBeInTheDocument()
    expect(document.querySelectorAll('.recharts-line-curve').length).toBeGreaterThanOrEqual(2)
  })

  it('MRD split: same, on both outcomes', async () => {
    const user = userEvent.setup()
    render(<SubgroupSurvival data={data} />)
    await user.click(screen.getByRole('button', { name: 'MRD Status' }))
    expect(screen.getByText(/These subgroups are defined by MRD status/)).toBeInTheDocument()
    await user.click(screen.getByRole('button', { name: 'PFS' }))
    expect(screen.getByText(/These subgroups are defined by MRD status/)).toBeInTheDocument()
    expect(screen.queryByText('HR (95% CI)')).not.toBeInTheDocument()
  })

  it('does not show hazard ratios for a post-baseline split even if a response carried them', async () => {
    const user = userEvent.setup()
    const leaky = { ...data, by_sct: strat({ not_comparable: ['stem cell transplant'] }) }
    render(<SubgroupSurvival data={leaky} />)
    await user.click(screen.getByRole('button', { name: 'SCT Status' }))
    expect(screen.queryByText('SCT vs No SCT')).not.toBeInTheDocument()
  })
})

describe('pathway outcomes', () => {
  it('keeps the comparison but warns that every pathway required reaching a second line', () => {
    render(<PathwayOutcomes data={{
      min_n: 5,
      pathways: [{ label: 'BR → R2', n: 40, os: base }, { label: 'BR → BR', n: 40, os: base }],
      os_p: 0.04,
      os_hr: [{ comparison: 'BR → BR', reference: 'BR → R2', ...hr() }],
    }} />)
    expect(screen.getByText('BR → BR vs BR → R2')).toBeInTheDocument()
    expect(screen.getByRole('row', { name: /BR → BR vs BR → R2/ })).toHaveTextContent('−9.2 mo')
    const footnote = screen.getByText(/Every pathway required a second line/)
    expect(footnote).toHaveTextContent('all of these patients survived to start one')
    expect(footnote).toHaveTextContent('differences between pathways in the time to second line can still bias the comparison')
  })
})

const metrics = (line: SurvivalLine): MetricsResponse => ({
  cohort: { count: line.n },
  survival: { os: line, pfs: nonOs, efs: nonOs },
  landmark_survival: { ...line, landmark_months: 6 },
  dor: { first_line: nonOs, second_line: nonOs },
}) as unknown as MetricsResponse

const test = (key: string, over: Partial<CohortSurvivalComparison> = {}): CohortSurvivalComparison => ({
  key, overlap: 0, different_diseases: false, reference_post_baseline: [], cohort_post_baseline: [],
  os: hr(), pfs: hr({ hr: 0.9, ci_low: 0.6, ci_high: 1.35, p_value: 0.61 }), efs: null,
  ...over,
})
const withheld = (key: string, over: Partial<CohortSurvivalComparison>) =>
  test(key, { os: null, pfs: null, efs: null, ...over })

const cohortSeries = (
  tests: (CohortSurvivalComparison | null)[], status: SurvivalTests['status'] = 'ready', primaryLabel = 'Stage I',
): CohortSeries[] => [
  { key: 'primary', label: primaryLabel, color: '#0d9488', metrics: metrics(base), loading: false },
  ...tests.map((t, i) => ({
    key: `saved:${i + 1}`, label: `Saved ${i + 1}`, color: '#2563eb', metrics: metrics(base), loading: false,
    vsPrimary: t, testsStatus: status,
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
    render(<KMCompare series={cohortSeries([withheld('saved:1', { overlap: 1234 })])} options={SURVIVAL_OPTIONS} />)
    expect(screen.getByText('Not tested against Stage I')).toBeInTheDocument()
    expect(reasonFor('Saved 1')).toHaveTextContent('1,234 patients are in both cohorts')
    expect(reasonFor('Saved 1')).toHaveTextContent('need two separate groups of patients')
    expect(screen.queryByText('HR (95% CI)')).not.toBeInTheDocument()
  })

  it('uses the singular for one shared patient', () => {
    render(<KMCompare series={cohortSeries([withheld('saved:1', { overlap: 1 })])} options={SURVIVAL_OPTIONS} />)
    expect(reasonFor('Saved 1')).toHaveTextContent('1 patient is in both cohorts')
  })

  it('withholds the test across diseases', () => {
    render(<KMCompare series={cohortSeries([withheld('saved:1', { different_diseases: true })])} options={SURVIVAL_OPTIONS} />)
    expect(reasonFor('Saved 1')).toHaveTextContent('The two cohorts are different diseases. Survival is not compared across diseases.')
    expect(reasonFor('Saved 1')).not.toHaveTextContent('in both cohorts')
    expect(screen.queryByText('HR (95% CI)')).not.toBeInTheDocument()
  })

  it('names the saved cohort when the saved cohort carries the post-baseline filter', () => {
    render(<KMCompare
      series={cohortSeries([withheld('saved:1', { cohort_post_baseline: ['second-line therapy', 'stem cell transplant'] })])}
      options={SURVIVAL_OPTIONS}
    />)
    expect(reasonFor('Saved 1')).toHaveTextContent(
      'Saved 1 is selected on second-line therapy, stem cell transplant, which happen after treatment starts')
    expect(reasonFor('Saved 1')).toHaveTextContent('immortal-time bias')
    expect(reasonFor('Saved 1')).not.toHaveTextContent('No SCT is selected')
  })

  it('names the primary cohort when the primary cohort carries it', () => {
    // Regression: primary "No SCT" vs saved "Stage III" printed "Stage III — selected on stem cell transplant".
    render(<KMCompare
      series={cohortSeries([withheld('saved:1', { reference_post_baseline: ['stem cell transplant'] })], 'ready', 'No SCT')}
      options={SURVIVAL_OPTIONS}
    />)
    const reason = reasonFor('Saved 1')
    expect(reason).toHaveTextContent('No SCT is selected on stem cell transplant, which happens after treatment starts')
    expect(reason).not.toHaveTextContent('Saved 1 is selected')
  })

  it('gives every reason that applies', () => {
    render(<KMCompare
      series={cohortSeries([withheld('saved:1', {
        overlap: 7, different_diseases: true,
        reference_post_baseline: ['MRD status'], cohort_post_baseline: ['stem cell transplant'],
      })])}
      options={SURVIVAL_OPTIONS}
    />)
    const reason = reasonFor('Saved 1')
    expect(reason).toHaveTextContent('7 patients are in both cohorts')
    expect(reason).toHaveTextContent('different diseases')
    expect(reason).toHaveTextContent('Saved 1 is selected on stem cell transplant')
    expect(reason).toHaveTextContent('Stage I is selected on MRD status')
  })

  it('shows tested and withheld cohorts side by side', () => {
    render(<KMCompare
      series={cohortSeries([test('saved:1'), withheld('saved:2', { overlap: 7 })])}
      options={SURVIVAL_OPTIONS}
    />)
    expect(screen.getByRole('row', { name: /Saved 1 vs\. Stage I/ })).toBeInTheDocument()
    expect(screen.queryByRole('row', { name: /Saved 2 vs\. Stage I/ })).not.toBeInTheDocument()
    expect(reasonFor('Saved 2')).toHaveTextContent('7 patients are in both cohorts')
  })

  it('isTestable requires every condition to hold', () => {
    expect(isTestable(test('a'))).toBe(true)
    expect(isTestable(test('a', { overlap: 1 }))).toBe(false)
    expect(isTestable(test('a', { different_diseases: true }))).toBe(false)
    expect(isTestable(test('a', { reference_post_baseline: ['x'] }))).toBe(false)
    expect(isTestable(test('a', { cohort_post_baseline: ['x'] }))).toBe(false)
  })

  it('shows nothing while the tests are loading', () => {
    render(<KMCompare series={cohortSeries([null, null], 'loading')} options={SURVIVAL_OPTIONS} />)
    expect(screen.queryByText(/Saved cohorts vs\./)).not.toBeInTheDocument()
    expect(screen.queryByText(/Not tested/)).not.toBeInTheDocument()
    expect(screen.queryByText(/unavailable/)).not.toBeInTheDocument()
  })

  it('says the tests are unavailable when the request failed, instead of showing nothing', () => {
    render(<KMCompare series={cohortSeries([null, null], 'error')} options={SURVIVAL_OPTIONS} />)
    expect(screen.getByRole('status')).toHaveTextContent('Survival tests unavailable.')
    expect(screen.getByRole('status')).toHaveTextContent('the curves above are unaffected')
    expect(screen.queryByText('HR (95% CI)')).not.toBeInTheDocument()
    expect(document.querySelectorAll('.recharts-line-curve').length).toBeGreaterThanOrEqual(2)
  })

  it('attaches no from-baseline test to curves on a different clock', () => {
    // Duration of response starts at response, not first-line start.
    render(<KMCompare series={cohortSeries([test('saved:1')])} options={DOR_OPTIONS} />)
    expect(screen.queryByText(/Saved cohorts vs\./)).not.toBeInTheDocument()
    expect(screen.queryByText('HR (95% CI)')).not.toBeInTheDocument()
    render(<KMCompare series={cohortSeries([null], 'error')} options={DOR_OPTIONS} />)
    expect(screen.queryByText(/unavailable/)).not.toBeInTheDocument()
  })

  it('shows per-cohort follow-up on OS, none on PFS, and labels the landmark clock', async () => {
    const user = userEvent.setup()
    const { unmount } = render(<KMCompare series={cohortSeries([test('saved:1')])} options={SURVIVAL_OPTIONS} />)
    expect(screen.getAllByText(/median follow-up 28\.4 mo/)).toHaveLength(2)
    await user.click(screen.getByRole('button', { name: 'PFS' }))
    expect(screen.queryByText(/median follow-up/)).not.toBeInTheDocument()
    unmount()

    render(<KMCompare series={cohortSeries([test('saved:1')])} options={LANDMARK_OPTIONS} />)
    expect(screen.getAllByText(/median follow-up 28\.4 mo from the landmark/)).toHaveLength(2)
  })
})
