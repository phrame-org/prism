import { cloneElement, type ReactElement } from 'react'
import { render, screen, within } from '@testing-library/react'
import userEvent from '@testing-library/user-event'
import { describe, expect, it, vi } from 'vitest'
import KMGroupChart from '../KMGroupChart'
import SurvivalCurves from '../SurvivalCurves'
import TTNT from '../TTNT'
import DurationOfResponse from '../DurationOfResponse'
import SubgroupSurvival from '../SubgroupSurvival'
import PathwayOutcomes from '../PathwayOutcomes'
import Pod24 from '../Pod24'
import LandmarkResponse from '../LandmarkResponse'
import ResponseRates from '../ResponseRates'
import { HazardRatioTable } from '../kmStats'
import type { HazardRatio, SubgroupSurvivalLine, SurvivalLine } from '../../../types'

vi.mock('recharts', async (importOriginal) => {
  const actual = await importOriginal<typeof import('recharts')>()
  return {
    ...actual,
    ResponsiveContainer: ({ children }: { children: ReactElement<{ width: number; height: number }> }) =>
      cloneElement(children, { width: 800, height: 340 }),
  }
})

/** A well-powered curve: 120 patients, 40 events, 36 months of follow-up. */
const solid: SurvivalLine = {
  n: 120, events: 40, median: 30, median_ci_lower: 24, median_ci_upper: null,
  low_events: false, min_events: 10,
  at_risk_monthly: Array.from({ length: 37 }, (_, m) => 120 - m * 3),
  curve: [
    { time: 0,  survival: 1,    at_risk: 120, ci_lower: 1,    ci_upper: 1 },
    { time: 12, survival: 0.8,  at_risk: 90,  ci_lower: 0.72, ci_upper: 0.86 },
    { time: 30, survival: 0.5,  at_risk: 40,  ci_lower: 0.4,  ci_upper: 0.59 },
    { time: 36, survival: 0.45, at_risk: 12,  ci_lower: 0.33, ci_upper: 0.56 },
  ],
}

/** The demo cohort: 7 patients, 2 events — a curve that must not be shown bare. */
const thin: SurvivalLine = {
  n: 7, events: 2, median: null, median_ci_lower: 9, median_ci_upper: null,
  low_events: true, min_events: 10,
  at_risk_monthly: [7, 7, 7, 7, 6, 6, 6, 6, 6, 5, 4, 4, 3],
  curve: [
    { time: 0,  survival: 1,     at_risk: 7, ci_lower: 1,     ci_upper: 1 },
    { time: 4,  survival: 0.857, at_risk: 7, ci_lower: 0.334, ci_upper: 0.979 },
    { time: 9,  survival: 0.686, at_risk: 5, ci_lower: 0.213, ci_upper: 0.912 },
    { time: 12, survival: 0.686, at_risk: 3, ci_lower: 0.213, ci_upper: 0.912 },
  ],
}

const empty: SurvivalLine = { n: 0, events: 0, median: null, curve: [] }
const labelled = (label: string, line: SurvivalLine): SubgroupSurvivalLine => ({ label, ...line })

const hr = (over: Partial<HazardRatio> = {}): HazardRatio => ({
  hr: 1.84, ci_low: 1.12, ci_high: 3.02, p_value: 0.0158,
  n_comparison: 60, events_comparison: 25, n_reference: 60, events_reference: 15,
  low_events: false, min_events: 10, ...over,
})

describe('KMGroupChart — every curve carries its uncertainty', () => {
  it('draws a shaded confidence band for each curve', () => {
    const { container } = render(
      <KMGroupChart lines={[labelled('A', solid), labelled('B', thin)]} />
    )
    expect(container.querySelectorAll('.recharts-area-area')).toHaveLength(2)
    expect(container.querySelectorAll('.recharts-line-curve')).toHaveLength(2)
  })

  it('shows n, event count and the median with its 95% CI in the legend', () => {
    render(<KMGroupChart lines={[labelled('A', solid)]} />)
    expect(screen.getByText(/n=120 · 40 events · median 30\.0 mo \(95% CI 24\.0–NE\)/)).toBeInTheDocument()
  })

  it('warns when a curve has too few events, naming the curve and the threshold', () => {
    render(<KMGroupChart lines={[labelled('Solid', solid), labelled('Stage I, male, ECOG 0', thin)]} />)
    const note = screen.getByRole('note')
    expect(note).toHaveTextContent('Too few events for firm conclusions')
    expect(note).toHaveTextContent('Stage I, male, ECOG 0 (2 events in 7 patients)')
    expect(note).toHaveTextContent('fewer than 10 events')
    expect(note).not.toHaveTextContent('Solid (')
  })

  it('still draws the thin curve — flagged, not hidden', () => {
    const { container } = render(<KMGroupChart lines={[labelled('Thin', thin)]} />)
    expect(container.querySelector('.recharts-line-curve')).toHaveAttribute('d')
    expect(screen.getByText(/median not reached \(95% CI 9\.0–NE\)/)).toBeInTheDocument()
  })

  it('does not warn about a well-powered curve', () => {
    render(<KMGroupChart lines={[labelled('A', solid)]} />)
    expect(screen.queryByRole('note')).not.toBeInTheDocument()
  })

  it('lists the number at risk under each axis tick', () => {
    render(<KMGroupChart lines={[labelled('A', solid)]} />)
    const row = within(screen.getByRole('table', { name: 'Number at risk' })).getByRole('row', { name: 'A' })
    // ticks at 0, 6, 12, … 36 months → 120 - 3·month
    expect(within(row).getAllByRole('cell').map((c) => c.textContent))
      .toEqual(['120', '102', '84', '66', '48', '30', '12'])
  })

  it('reports nobody at risk past the end of a shorter curve', () => {
    render(<KMGroupChart lines={[labelled('Long', solid), labelled('Short', thin)]} />)
    const row = within(screen.getByRole('table', { name: 'Number at risk' })).getByRole('row', { name: 'Short' })
    expect(within(row).getAllByRole('cell').map((c) => c.textContent))
      .toEqual(['7', '6', '3', '0', '0', '0', '0'])
  })

  it('omits the at-risk table rather than guessing when the API sent no counts', () => {
    render(<KMGroupChart lines={[labelled('A', { ...solid, at_risk_monthly: undefined })]} />)
    expect(screen.queryByRole('table', { name: 'Number at risk' })).not.toBeInTheDocument()
  })
})

describe('every KM view goes through the shared chart', () => {
  it('main survival chart: bands, at-risk table and thin warning', () => {
    const { container } = render(<SurvivalCurves data={{ os: thin, pfs: solid, efs: empty }} />)
    expect(container.querySelectorAll('.recharts-area-area')).toHaveLength(2)
    expect(screen.getByRole('table', { name: 'Number at risk' })).toBeInTheDocument()
    expect(screen.getByRole('note')).toHaveTextContent('OS (2 events in 7 patients)')
  })

  it('TTNT: bands and events — it previously drew neither', () => {
    const { container } = render(<TTNT data={{ line_1_to_2: solid, line_2_to_3: thin }} />)
    expect(container.querySelectorAll('.recharts-area-area')).toHaveLength(2)
    expect(screen.getAllByText('1L → 2L').length).toBeGreaterThan(0)
    expect(screen.getByText(/n=120 · 40 events/)).toBeInTheDocument()
    expect(screen.getByRole('note')).toHaveTextContent('2L → 3L (2 events in 7 patients)')
  })

  it('duration of response: band for the selected line, switching with the toggle', async () => {
    const user = userEvent.setup()
    const { container } = render(<DurationOfResponse data={{ first_line: solid, second_line: thin }} />)
    expect(container.querySelectorAll('.recharts-area-area')).toHaveLength(1)
    expect(screen.queryByRole('note')).not.toBeInTheDocument()
    await user.click(screen.getByRole('button', { name: '2nd Line' }))
    expect(screen.getByRole('note')).toHaveTextContent('2nd Line (2 events in 7 patients)')
  })

  it('duration of response: empty line keeps the toggle usable', async () => {
    const user = userEvent.setup()
    render(<DurationOfResponse data={{ first_line: empty, second_line: solid }} />)
    expect(screen.getByText('No data available')).toBeInTheDocument()
    await user.click(screen.getByRole('button', { name: '2nd Line' }))
    expect(screen.getByText(/n=120/)).toBeInTheDocument()
  })
})

describe('comparisons: hazard ratio and log-rank p', () => {
  it('shows the cohort against the rest of its population on the survival chart', () => {
    render(
      <SurvivalCurves
        data={{ os: solid, pfs: solid, efs: solid }}
        comparison={{
          reference_label: 'Rest of Mantle Cell Lymphoma population',
          os: hr(), pfs: hr({ hr: 0.9, ci_low: 0.6, ci_high: 1.35, p_value: 0.61 }), efs: null,
        }}
      />
    )
    expect(screen.getByText('This cohort vs. rest of Mantle Cell Lymphoma population')).toBeInTheDocument()
    // The number-at-risk table has rows too — scope to the comparison table
    const rows = within(screen.getByRole('table', { name: '' })).getAllByRole('row')
    const os = rows.find((r) => within(r).queryByText('OS'))!
    expect(os).toHaveTextContent('25/60 · 15/60')
    expect(os).toHaveTextContent('1.84 (1.12–3.02)')
    expect(os).toHaveTextContent('0.016')
    expect(rows.find((r) => within(r).queryByText('PFS'))).toHaveTextContent('0.90 (0.60–1.35)')
    expect(rows.find((r) => within(r).queryByText('EFS'))).toHaveTextContent('not estimable')
    expect(screen.getByText(/Exploratory, unadjusted comparison/)).toBeInTheDocument()
  })

  it('withholds the comparison, and says why, for a cohort defined after treatment start', () => {
    render(
      <SurvivalCurves
        data={{ os: solid, pfs: solid, efs: solid }}
        comparison={{
          reference_label: 'Rest of Multiple Myeloma population',
          not_comparable: ['second-line therapy', 'stem cell transplant'],
          os: null, pfs: null, efs: null,
        }}
      />
    )
    expect(screen.getByText('This cohort vs. rest of Multiple Myeloma population')).toBeInTheDocument()
    expect(screen.getByText(/selected on second-line therapy, stem cell transplant/)).toBeInTheDocument()
    expect(screen.getByText(/immortal-time bias/)).toBeInTheDocument()
    expect(screen.queryByText('HR (95% CI)')).not.toBeInTheDocument()
  })

  it('has no comparison block when the cohort is the whole population', () => {
    render(<SurvivalCurves data={{ os: solid, pfs: solid, efs: solid }} />)
    expect(screen.queryByText(/This cohort vs\./)).not.toBeInTheDocument()
  })

  it('does not attach the from-baseline comparison to a landmark chart', () => {
    render(
      <SurvivalCurves
        landmarkMonths={6}
        data={{ os: solid, pfs: empty, efs: empty }}
        comparison={{ reference_label: 'Rest of X population', os: hr(), pfs: null, efs: null }}
      />
    )
    expect(screen.queryByText(/This cohort vs\./)).not.toBeInTheDocument()
  })

  it('flags a comparison with a thin arm and explains the flag', () => {
    render(
      <HazardRatioTable
        title="Comparison"
        rows={[{ label: 'OS', stat: hr({ events_comparison: 2, n_comparison: 7, low_events: true }) }]}
      />
    )
    expect(screen.getByText('few events')).toBeInTheDocument()
    expect(screen.getByText(/fewer than 10 events; their hazard\s+ratios and RMST differences are unreliable/)).toBeInTheDocument()
    expect(screen.getByText('1.84 (1.12–3.02)')).toBeInTheDocument()   // still shown
  })

  it('renders nothing without rows', () => {
    const { container } = render(<HazardRatioTable title="Comparison" rows={[]} />)
    expect(container).toBeEmptyDOMElement()
  })

  it('subgroup chart lists each subgroup against its reference, following the outcome toggle', async () => {
    const user = userEvent.setup()
    const strat = {
      os: [labelled('Standard Risk', solid), labelled('High Risk', thin)],
      pfs: [labelled('Standard Risk', solid)],
      os_p: 0.0158, pfs_p: null,
      os_hr: [{ comparison: 'High Risk', reference: 'Standard Risk', ...hr() }],
      pfs_hr: [],
    }
    const none = { os: [], pfs: [] }
    render(<SubgroupSurvival data={{ by_stage: strat, by_cytogenetics: none, by_sct: none, by_mrd: none }} />)
    expect(screen.getByText('High Risk vs Standard Risk')).toBeInTheDocument()
    expect(screen.getByText('p = 0.016')).toBeInTheDocument()
    await user.click(screen.getByRole('button', { name: 'PFS' }))
    expect(screen.queryByText('High Risk vs Standard Risk')).not.toBeInTheDocument()
  })

  it('pathway chart shows the overall log-rank p and HRs vs. the most common pathway', () => {
    render(
      <PathwayOutcomes
        data={{
          min_n: 5,
          pathways: [{ label: 'BR → R2', n: 120, os: solid }, { label: 'BR → BR', n: 7, os: thin }],
          os_p: 0.0004,
          os_hr: [{ comparison: 'BR → BR', reference: 'BR → R2', ...hr({ low_events: true }) }],
        }}
      />
    )
    expect(screen.getByText('p < 0.001')).toBeInTheDocument()
    expect(screen.getByText('BR → BR vs BR → R2')).toBeInTheDocument()
    expect(screen.getByText('few events')).toBeInTheDocument()
  })

  it('POD24 shows its rate with a CI and the hazard ratio against no-POD24', () => {
    render(
      <Pod24
        data={{
          clock_start: 'first_line_start_date', window_months: 24, landmark_months: 24,
          groups: [
            { key: 'pod24', label: 'POD24', count: 3, pct: 25 },
            { key: 'no_pod24', label: 'No POD24', count: 9, pct: 75 },
          ],
          os: [labelled('POD24', thin), labelled('No POD24', solid)],
          os_p: 0.0158,
          os_hr: [{ comparison: 'POD24', reference: 'No POD24', ...hr() }],
          pod24_rate: { count: 3, n: 12, pct: 25, ci_low: 8.9, ci_high: 53.2, low_n: false },
        }}
      />
    )
    expect(screen.getByText('25.0% (95% CI 8.9–53.2)')).toBeInTheDocument()
    expect(screen.getByText(/Kaplan-Meier estimate at 24 months/)).toBeInTheDocument()
    expect(screen.getByText(/3 events among\s+12 patients with follow-up/)).toBeInTheDocument()
    expect(screen.getByText('POD24 vs No POD24')).toBeInTheDocument()
    expect(screen.getByText('1.84 (1.12–3.02)')).toBeInTheDocument()
  })
})

describe('rates carry Wilson intervals', () => {
  const landmarks = {
    clock_start: 'first_line_start_date',
    landmarks: [
      { months: 12, cr_count: 6, evaluable: 12, pct: 50, ci_low: 25.4, ci_high: 74.6, low_n: false },
      { months: 24, cr_count: 3, evaluable: 3, pct: 100, ci_low: 43.9, ci_high: 100, low_n: true },
    ],
  }

  it('landmark response: interval beside each rate and whiskers on the bars', () => {
    const { container } = render(<LandmarkResponse data={landmarks} />)
    expect(screen.getByText(/6\/12 evaluable · 50\.0% \(95% CI 25\.4–74\.6\)/)).toBeInTheDocument()
    expect(screen.getByText(/Whiskers = 95% CI/)).toBeInTheDocument()
    expect(container.querySelectorAll('.recharts-errorBar').length).toBeGreaterThan(0)
  })

  it('landmark response: flags a 3-of-3 rate instead of presenting it as 100%', () => {
    render(<LandmarkResponse data={landmarks} />)
    expect(screen.getByRole('note')).toHaveTextContent('CR24 (3 evaluable)')
    expect(screen.getByRole('note')).not.toHaveTextContent('CR12')
  })

  it('response rates table: ORR interval and a small-n marker per regimen', async () => {
    const user = userEvent.setup()
    render(
      <ResponseRates
        title="First line"
        data={[
          { therapy: 'BR', outcomes: { 'Complete Response': 12 }, total: 20, orr_pct: 60,
            orr: { count: 12, n: 20, pct: 60, ci_low: 38.7, ci_high: 78.1, low_n: false } },
          { therapy: 'R-CHOP', outcomes: { 'Partial Response': 3 }, total: 3, orr_pct: 100,
            orr: { count: 3, n: 3, pct: 100, ci_low: 43.9, ci_high: 100, low_n: true } },
        ]}
      />
    )
    await user.click(screen.getByRole('button', { name: 'Table' }))
    expect(screen.getByText('38.7–78.1')).toBeInTheDocument()
    expect(screen.getByText('43.9–100.0')).toBeInTheDocument()
    expect(screen.getAllByText('small n')).toHaveLength(1)
  })

  it('response rates table: tolerates rows without an interval', async () => {
    const user = userEvent.setup()
    render(<ResponseRates title="First line" data={[{ therapy: 'BR', outcomes: {}, total: 20, orr_pct: 60 }]} />)
    await user.click(screen.getByRole('button', { name: 'Table' }))
    expect(screen.getByText('—')).toBeInTheDocument()
  })
})
