import { l } from '../i18n'
import { useEffect, useId, useMemo, useRef, useState } from 'react'
import { linearScale, niceTicks, splitOnBreak } from './scales'

/**
 * Categorical series colours: the --series tokens (tokens.css), in fixed order and never
 * cycled; a sixth series is not drawn.
 */
const SERIES_COLORS = [1, 2, 3, 4, 5].map((n) => `var(--series-${n})`)

type SeriesPoint = {
  /** Period start, ISO date; the x position. */
  date: string
  /** Period label shown in the tooltip ('2024-03', '2021-2024', 'ESS11 (2023-2024)'). */
  label: string
  value: number
  low?: number | null
  high?: number | null
  breakBefore?: boolean
}
type Series = {
  key: string
  name: string
  points: SeriesPoint[]
}

type Props = {
  series: Series[]
  label: string
  format: (value: number) => string
  /** Colour index per series key, so a series keeps its colour when others are removed; or
   * the colour itself. */
  colorOf: (key: string) => number | string
  /** Fixed bottom of the y axis, for measures whose floor is not zero (AUC: 0.5). */
  yTo?: number
  yFrom?: number
}

const BASE_MARGIN = { top: 20, right: 24, bottom: 40, left: 64 }
const time = (date: string) => Date.parse(date)

/**
 * Up to five series on a true time axis, with each point's confidence interval as a band
 * where the source publishes one. Hovering shows every series at the nearest period.
 * The y axis includes zero and negative values unless the caller explicitly supplies a floor.
 */
export default function MultiLineChart({
  series,
  label,
  format,
  colorOf,
  yFrom,
  yTo,
}: Props) {
  const svg = useRef<SVGSVGElement>(null)
  const container = useRef<HTMLElement>(null)
  const hintId = useId()
  const [width, setWidth] = useState(900)
  const hasPoints = series.some((item) => item.points.length > 0)
  useEffect(() => {
    if (!container.current) return
    const observer = new ResizeObserver(([entry]) =>
      setWidth(Math.max(300, Math.min(1100, entry.contentRect.width))),
    )
    observer.observe(container.current)
    return () => observer.disconnect()
  }, [hasPoints])
  const WIDTH = width
  const HEIGHT = width < 540 ? 300 : 360
  const paint = (key: string) => {
    const color = colorOf(key)
    return typeof color === 'string' ? color : SERIES_COLORS[color]
  }
  const [hover, setHover] = useState<number | null>(null)
  const MARGIN = BASE_MARGIN
  const plotW = WIDTH - MARGIN.left - MARGIN.right
  const plotH = HEIGHT - MARGIN.top - MARGIN.bottom

  const { x, y, ticks, years, dates } = useMemo(() => {
    const all = series.flatMap((s) => s.points)
    const values = all.flatMap((p) => [
      p.value,
      p.low ?? p.value,
      p.high ?? p.value,
    ])
    const max = Math.max(yTo ?? -Infinity, ...values)
    const min = Math.min(...values)
    // Keep a consistent baseline across filters; include negative observations.
    const from = yFrom ?? Math.min(0, Math.floor(min))
    const ticks = niceTicks(max - from).map((tick) => tick + from)
    const times = all.map((p) => time(p.date))
    const t0 = Math.min(...times)
    const t1 = Math.max(...times)
    const x = linearScale(
      [t0, t1 === t0 ? t0 + 1 : t1],
      [MARGIN.left, MARGIN.left + plotW],
    )
    const y = linearScale(
      [from, ticks.at(-1)!],
      [MARGIN.top + plotH, MARGIN.top],
    )
    const firstYear = new Date(t0).getUTCFullYear()
    const lastYear = new Date(t1).getUTCFullYear()
    const step = Math.max(
      1,
      Math.ceil((lastYear - firstYear + 1) / (width < 540 ? 4 : 8)),
    )
    const years: number[] = []
    for (let year = firstYear; year <= lastYear; year += step) {
      if (Date.UTC(year, 0, 1) >= t0) years.push(year)
    }
    const dates = [...new Set(all.map((p) => p.date))].sort()
    return { x, y, ticks, years, dates }
  }, [series, plotW, plotH, yFrom, yTo, MARGIN.left, MARGIN.top, width])

  if (!series.length || !dates.length) return null

  const onMove = (event: React.PointerEvent<SVGSVGElement>) => {
    const box = svg.current?.getBoundingClientRect()
    if (!box) return
    const px = ((event.clientX - box.left) / box.width) * WIDTH
    let nearest = 0
    dates.forEach((date, index) => {
      if (Math.abs(x(time(date)) - px) < Math.abs(x(time(dates[nearest])) - px))
        nearest = index
    })
    setHover(nearest)
  }
  const hoverDate =
    hover === null ? null : dates[Math.min(hover, dates.length - 1)]
  const hoverX = hoverDate ? x(time(hoverDate)) : 0

  return (
    <figure className="multi-chart" ref={container}>
      {/* One series is named by the chart's title; a legend would repeat it. */}
      {series.length > 1 && (
        <ul className="chart-legend" aria-label={l('Series', 'Serier')}>
          {series.map((s) => (
            <li key={s.key}>
              <span
                className="legend-swatch"
                style={{ background: paint(s.key) }}
              />
              {s.name}
            </li>
          ))}
        </ul>
      )}
      <div className="chart-wrap">
        <svg
          ref={svg}
          viewBox={`0 0 ${WIDTH} ${HEIGHT}`}
          role="img"
          aria-label={label}
          aria-describedby={hintId}
          tabIndex={0}
          onFocus={() => setHover(dates.length - 1)}
          onKeyDown={(event) => {
            if (
              !['ArrowLeft', 'ArrowRight', 'Home', 'End', 'Escape'].includes(
                event.key,
              )
            )
              return
            event.preventDefault()
            if (event.key === 'Escape') setHover(null)
            else if (event.key === 'Home') setHover(0)
            else if (event.key === 'End') setHover(dates.length - 1)
            else
              setHover((current) =>
                Math.max(
                  0,
                  Math.min(
                    dates.length - 1,
                    (current ?? dates.length - 1) +
                      (event.key === 'ArrowLeft' ? -1 : 1),
                  ),
                ),
              )
          }}
          onPointerDown={onMove}
          onPointerMove={onMove}
        >
          {ticks.map((tick) => (
            <g key={tick}>
              <line
                x1={MARGIN.left}
                x2={WIDTH - MARGIN.right}
                y1={y(tick)}
                y2={y(tick)}
                className="grid-line"
              />
              <text
                x={MARGIN.left - 10}
                y={y(tick) + 4}
                textAnchor="end"
                className="axis-label"
              >
                {format(tick)}
              </text>
            </g>
          ))}
          {years.map((year) => (
            <text
              key={year}
              x={x(Date.UTC(year, 0, 1))}
              y={HEIGHT - 12}
              textAnchor="middle"
              className="axis-label"
            >
              {year}
            </text>
          ))}
          {series.map((s) => {
            const color = paint(s.key)
            return (
              <g key={s.key}>
                {splitOnBreak(s.points).map((segment, segmentIndex) => {
                  const banded = segment.filter(
                    (p) => p.low != null && p.high != null,
                  )
                  const band =
                    banded.length > 1
                      ? banded
                          .map((p) => `${x(time(p.date))},${y(p.high!)}`)
                          .join(' ') +
                        ' ' +
                        [...banded]
                          .reverse()
                          .map((p) => `${x(time(p.date))},${y(p.low!)}`)
                          .join(' ')
                      : null
                  const line = segment
                    .map((p) => `${x(time(p.date))},${y(p.value)}`)
                    .join(' ')
                  return (
                    <g key={segmentIndex}>
                      {band && (
                        <polygon points={band} fill={color} opacity={0.12} />
                      )}
                      {segment.length === 1 &&
                        banded.map((p) => (
                          <path
                            key={p.date}
                            className="interval-whisker"
                            d={`M${x(time(p.date))},${y(p.low!)}V${y(p.high!)}M${x(time(p.date)) - 3},${y(p.low!)}h6M${x(time(p.date)) - 3},${y(p.high!)}h6`}
                            fill="none"
                            stroke={color}
                            strokeWidth={1.5}
                          />
                        ))}
                      <polyline
                        points={line}
                        fill="none"
                        stroke={color}
                        strokeWidth={2}
                        strokeLinejoin="round"
                        vectorEffect="non-scaling-stroke"
                      />
                    </g>
                  )
                })}
                {s.points.length < 40 &&
                  s.points.map((p) => (
                    <circle
                      className="round"
                      key={p.date}
                      cx={x(time(p.date))}
                      cy={y(p.value)}
                      r={4}
                      fill={color}
                      stroke="var(--page)"
                      strokeWidth={2}
                    />
                  ))}
              </g>
            )
          })}
          {hoverDate && (
            <line
              x1={hoverX}
              x2={hoverX}
              y1={MARGIN.top}
              y2={MARGIN.top + plotH}
              className="crosshair"
            />
          )}
        </svg>
        {hoverDate && (
          <div className="chart-tooltip" role="status">
            {series.map((s) => {
              const point = s.points.find((p) => p.date === hoverDate)
              return point ? (
                <div key={s.key}>
                  <span
                    className="legend-swatch"
                    style={{ background: paint(s.key) }}
                  />
                  <strong>{format(point.value)}</strong> {s.name}
                  <small>, {point.label}</small>
                </div>
              ) : null
            })}
          </div>
        )}
      </div>
      <figcaption className="chart-guidance" id={hintId}>
        {l(
          'Point to or tap a period for exact values. Use the arrow keys when the chart is focused.',
          'Peka eller tryck på en tidpunkt för exakta värden. Använd piltangenterna när grafen är markerad.',
        )}
      </figcaption>
    </figure>
  )
}
