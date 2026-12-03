import { useMemo } from 'react'
import type { ReactNode } from 'react'
import {
  ComposedChart,
  Area,
  Line,
  XAxis,
  YAxis,
  Tooltip,
  ResponsiveContainer,
  ReferenceLine,
} from 'recharts'
import { atRiskAt, formatFollowUp, formatMedian, kmTicks, mergeKMCurves } from '../../utils/kmChartUtils'
import type { SubgroupSurvivalLine } from '../../types'
import { ThinDataWarning } from './kmStats'

interface Props {
  lines: SubgroupSurvivalLine[]
  xLabel?: string
  /** Optional content appended to the legend row (e.g. a p-value badge). */
  legendExtra?: ReactNode
  /** Per-line stroke colors, indexed like `lines`; defaults to the subgroup palette. */
  colors?: readonly string[]
  yLabel?: string
  height?: number
  /**
   * Clock the lines' median follow-up is measured on when it is not first-line
   * start, e.g. "from the landmark". Appended to each follow-up figure.
   */
  followUpFrom?: string
}

const DEFAULT_COLORS = ['#2563eb', '#dc2626', '#059669', '#d97706', '#7c3aed']

// Plot-area insets. The number-at-risk table below the chart uses the same
// insets so its columns sit under the x-axis ticks.
const Y_AXIS_WIDTH = 56
const MARGIN = { top: 4, right: 24, left: 0, bottom: 24 }
const PLOT_LEFT = MARGIN.left + Y_AXIS_WIDTH
const PLOT_RIGHT = MARGIN.right

type ChartLine = SubgroupSurvivalLine & { color: string }
type Row = Record<string, number>

const pct = (v: number) => `${(v * 100).toFixed(1)}%`

const CENSOR_MARK_ARM = 4

/** A "+" centred on (cx, cy). */
function CensorPlus({ cx, cy }: { cx: number; cy: number }) {
  return (
    <>
      <line x1={cx} x2={cx} y1={cy - CENSOR_MARK_ARM} y2={cy + CENSOR_MARK_ARM} />
      <line x1={cx - CENSOR_MARK_ARM} x2={cx + CENSOR_MARK_ARM} y1={cy} y2={cy} />
    </>
  )
}

/**
 * Recharts `dot` renderer drawing a small "+" on the curve at each censoring
 * time. A plain vertical tick disappears when the censoring is tied with an
 * event, because it lands on the step's vertical riser; the cross-bar keeps
 * it visible there, and the upright keeps it visible on a flat step.
 * Rows without a censoring for this line have no value and draw nothing.
 */
function censorMark(color: string) {
  return function CensorMark({ cx, cy, index }: { cx?: number; cy?: number; index?: number }) {
    if (cx == null || cy == null || Number.isNaN(cx) || Number.isNaN(cy)) return <g key={index} />
    return (
      <g key={index} className="km-censor-mark" stroke={color} strokeWidth={1.25}>
        <CensorPlus cx={cx} cy={cy} />
      </g>
    )
  }
}

function KMTooltip({ active, payload, lines }: {
  active?: boolean
  payload?: readonly { payload?: Row }[]
  lines: ChartLine[]
}) {
  const row = payload?.[0]?.payload
  if (!active || !row) return null
  return (
    <div className="rounded border border-gray-200 bg-white px-3 py-2 text-xs shadow-sm">
      <div className="font-medium text-gray-700 mb-1">{row.time} months</div>
      {lines.map((line, i) => {
        const s = row[`g${i}`]
        if (s == null) return null
        const lo = row[`g${i}_lower`]
        const hi = row[`g${i}_upper`]
        return (
          <div key={`${line.label}-${i}`} style={{ color: line.color }}>
            {line.label}: {pct(s)}
            {lo != null && hi != null && (
              <span className="text-gray-500"> (95% CI {pct(lo)}–{pct(hi)})</span>
            )}
          </div>
        )
      })}
    </div>
  )
}

/**
 * Shared Kaplan-Meier step chart for a set of labelled survival lines. Every
 * KM view in the app renders through this component so each curve always
 * carries its own uncertainty: a shaded 95% confidence band, n and event
 * counts, the median with its 95% CI, censoring marks, a number-at-risk
 * table, and a warning when a curve rests on too few events. Curves on the
 * overall-survival clock also show their median follow-up (the API sends it
 * for no other clock).
 *
 * Censoring marks are all-or-nothing per chart. The API withholds a curve's
 * censoring times (`censor_times: null`) when it has more distinct ones than
 * `max_censor_marks` — on a large cohort the marks would merge into a bar.
 * If any curve on the chart is withheld, no curve gets marks and a note says
 * so: marks on some curves only would read as "the others had no censoring".
 *
 * Lines with no curve points are dropped from the plot and legend.
 */
export default function KMGroupChart({
  lines, xLabel = 'Months from 1st-line start', legendExtra, colors, yLabel = 'Survival probability',
  height = 300, followUpFrom,
}: Props) {
  // Keep each line's color tied to its original index even after empty lines are dropped.
  const validLines = useMemo<ChartLine[]>(
    () => (lines ?? [])
      .map((l, i) => ({ ...l, color: (colors ?? DEFAULT_COLORS)[i % (colors ?? DEFAULT_COLORS).length] }))
      .filter((l) => l.curve && l.curve.length > 0),
    [lines, colors]
  )

  // Curves whose censoring times the API withheld as too many to draw.
  const marksWithheld = useMemo(() => validLines.filter((l) => l.censor_times === null), [validLines])
  const showCensorMarks =
    validLines.every((l) => Array.isArray(l.censor_times)) &&
    validLines.some((l) => (l.censor_times?.length ?? 0) > 0)

  const chartData = useMemo(
    () => mergeKMCurves(validLines.map((l, i) => ({
      key: `g${i}`, curve: l.curve, censorTimes: showCensorMarks ? l.censor_times : undefined,
    }))),
    [validLines, showCensorMarks]
  )

  const ticks = useMemo(
    () => kmTicks(Math.max(0, ...validLines.map((l) => l.curve[l.curve.length - 1].time))),
    [validLines]
  )
  const xMax = ticks[ticks.length - 1]

  if (validLines.length === 0) {
    return (
      <div className="flex items-center justify-center h-40 text-gray-400 text-sm">
        No data available
      </div>
    )
  }

  const thin = validLines.filter((l) => l.low_events)
  const showAtRisk = xMax > 0 && validLines.every((l) => (l.at_risk_monthly?.length ?? 0) > 0)

  return (
    <div>
      {thin.length > 0 && (
        <ThinDataWarning>
          <span className="font-semibold">Too few events for firm conclusions.</span>{' '}
          {thin.map((l) => `${l.label} (${l.events ?? 0} ${l.events === 1 ? 'event' : 'events'} in ${l.n} patients)`).join(', ')}
          {thin.length === 1 ? ' has' : ' have'} {thin[0].min_events != null ? `fewer than ${thin[0].min_events} events` : 'too few events'}.
          Read {thin.length === 1 ? 'this curve' : 'these curves'} with the confidence band;
          medians, comparisons and RMST differences are unreliable.
        </ThinDataWarning>
      )}

      {/* Legend */}
      <div className="flex flex-wrap items-center gap-4 mb-4">
        <div className="flex flex-wrap gap-x-6 gap-y-1">
          {validLines.map((line, i) => (
            <div key={`${line.label}-${i}`} className="flex items-center gap-2">
              <span className="inline-block w-8 h-0.5" style={{ backgroundColor: line.color }} />
              <span className="text-xs text-gray-600">
                <span className="font-semibold">{line.label}</span>
                {' · n='}{line.n}
                {line.events != null && ` · ${line.events} ${line.events === 1 ? 'event' : 'events'}`}
                {' · '}{formatMedian(line)}
                {formatFollowUp(line, followUpFrom) && (
                  <span title={`Reverse Kaplan-Meier estimate on overall survival: how long patients would have been followed had none of them died. NE = not estimable${line.min_events != null ? ` (fewer than ${line.min_events} patients censored, or too few to reach the median)` : ''}.`}>
                    {' · '}{formatFollowUp(line, followUpFrom)}
                  </span>
                )}
              </span>
            </div>
          ))}
          {showCensorMarks && (
            <div className="flex items-center gap-1.5 text-xs text-gray-500">
              <svg width="10" height="10" aria-hidden="true" stroke="#6b7280" strokeWidth="1.25">
                <CensorPlus cx={5} cy={5} />
              </svg>
              censored
            </div>
          )}
        </div>
        {legendExtra}
      </div>

      {marksWithheld.length > 0 && (
        <p className="text-[11px] text-gray-400 -mt-2 mb-3">
          Censoring marks are not drawn: {marksWithheld.map((l) => l.label).join(', ')}{' '}
          {marksWithheld.length === 1 ? 'has' : 'have'} more than{' '}
          {marksWithheld[0].max_censor_marks ?? 'the maximum number of'} distinct censoring times,
          too many to show legibly. The number-at-risk table shows how follow-up thins out.
        </p>
      )}

      <ResponsiveContainer width="100%" height={height}>
        <ComposedChart data={chartData} margin={MARGIN}>
          <XAxis
            dataKey="time"
            type="number"
            label={{ value: xLabel, position: 'insideBottom', offset: -12, fontSize: 11 }}
            tick={{ fontSize: 11 }}
            ticks={ticks}
            domain={[0, xMax]}
          />
          <YAxis
            width={Y_AXIS_WIDTH}
            domain={[0, 1]}
            tickFormatter={(v: number) => `${(v * 100).toFixed(0)}%`}
            tick={{ fontSize: 11 }}
            label={{ value: yLabel, angle: -90, position: 'insideLeft', fontSize: 11, offset: 10 }}
          />
          <Tooltip content={(props) => (
            <KMTooltip
              active={props.active}
              payload={props.payload as readonly { payload?: Row }[] | undefined}
              lines={validLines}
            />
          )} />
          <ReferenceLine y={0.5} stroke="#9ca3af" strokeDasharray="4 4" />
          {/* 95% confidence bands — drawn first so the curves sit on top */}
          {validLines.map((line, i) => (
            <Area
              key={`${line.label}-${i}_band`}
              type="stepAfter"
              dataKey={(d: Row) =>
                d[`g${i}_lower`] != null && d[`g${i}_upper`] != null
                  ? [d[`g${i}_lower`], d[`g${i}_upper`]]
                  : undefined
              }
              name={`g${i}_band`}
              stroke="none"
              fill={line.color}
              fillOpacity={0.14}
              activeDot={false}
              legendType="none"
              isAnimationActive={false}
            />
          ))}
          {validLines.map((line, i) => (
            <Line
              key={`${line.label}-${i}`}
              type="stepAfter"
              dataKey={`g${i}`}
              name={`g${i}`}
              stroke={line.color}
              strokeWidth={2}
              dot={false}
              // Bands are static, so the curve must not lag behind them on a draw-in animation
              isAnimationActive={false}
            />
          ))}
          {/* Censoring marks: an invisible line whose only drawn part is its dots */}
          {showCensorMarks && validLines.map((line, i) => (
            <Line
              key={`${line.label}-${i}_censor`}
              dataKey={`g${i}_censor`}
              name={`g${i}_censor`}
              stroke="none"
              dot={censorMark(line.color)}
              activeDot={false}
              legendType="none"
              tooltipType="none"
              isAnimationActive={false}
            />
          ))}
        </ComposedChart>
      </ResponsiveContainer>

      {showAtRisk && (
        <div className="mt-1">
          <div className="text-[11px] font-medium text-gray-500" style={{ paddingLeft: PLOT_LEFT }} aria-hidden="true">
            Number at risk
          </div>
          <div role="table" aria-label="Number at risk">
            <div role="row" className="sr-only">
              <span role="columnheader">Group</span>
              {ticks.map((t) => <span key={t} role="columnheader">{t} months</span>)}
            </div>
            {validLines.map((line, i) => (
              <div
                key={`${line.label}-${i}`}
                role="row"
                aria-label={line.label}
                className="relative h-4"
                style={{ marginLeft: PLOT_LEFT, marginRight: PLOT_RIGHT }}
              >
                {/* Row header in the y-axis gutter: colour swatch plus the (truncated) label,
                    so rows are not identified by colour alone */}
                <span
                  role="rowheader"
                  title={line.label}
                  className="absolute top-0 flex items-center gap-1 text-[10px] text-gray-600"
                  style={{ left: -PLOT_LEFT, width: PLOT_LEFT - 10 }}
                >
                  <span
                    aria-hidden="true"
                    className="inline-block w-2 h-2 rounded-full flex-shrink-0"
                    style={{ backgroundColor: line.color }}
                  />
                  <span className="truncate">{line.label}</span>
                </span>
                {ticks.map((t) => (
                  <span
                    key={t}
                    role="cell"
                    className="absolute -translate-x-1/2 text-[11px] tabular-nums text-gray-700"
                    style={{ left: `${(t / xMax) * 100}%` }}
                  >
                    {atRiskAt(line.at_risk_monthly, t)}
                  </span>
                ))}
              </div>
            ))}
          </div>
        </div>
      )}
    </div>
  )
}
