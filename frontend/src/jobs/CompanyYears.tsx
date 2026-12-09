/**
 * The employer's financial years from its digital annual reports at Bolagsverket (companies.py):
 * average employees, net turnover and the year's result, one bar per year with its value written
 * out. A year without a figure has no bar; nothing is estimated. Shown only when a report was read.
 */
import { l } from '../i18n'
import type { CompanyYear } from './model'

type Key = 'employees' | 'revenue' | 'profit'

const MSEK = (v: number) =>
  `${(v / 1e6).toLocaleString('sv-SE', { maximumFractionDigits: 1 })} ${l('MSEK', 'mkr')}`
const PEOPLE = (v: number) => Math.round(v).toLocaleString('sv-SE')

const SERIES: [Key, [string, string], (v: number) => string][] = [
  ['employees', ['Employees (average)', 'Anställda (medeltal)'], PEOPLE],
  ['revenue', ['Net turnover', 'Nettoomsättning'], MSEK],
  ['profit', ["The year's result", 'Årets resultat'], MSEK],
]

function Bars({
  years,
  pick,
  name,
  show,
}: {
  years: CompanyYear[]
  pick: Key
  name: [string, string]
  show: (v: number) => string
}) {
  const rows = years.filter((y) => y[pick] != null)
  if (rows.length === 0) return null
  const top = Math.max(...rows.map((y) => Math.abs(y[pick]!)), 1)
  return (
    <figure className="ja-years ja-brick-chart" data-series={pick}>
      <figcaption className="ja-label">{l(...name)}</figcaption>
      <ol>
        {rows.map((y) => (
          <li key={y.year_end}>
            <span className="ja-years-label">{y.year_end.slice(0, 4)}</span>
            <span className="ja-years-track">
              <span
                className="ja-years-bar"
                data-negative={y[pick]! < 0 || undefined}
                style={{
                  inlineSize: `${Math.max((Math.abs(y[pick]!) / top) * 100, 3)}%`,
                }}
              />
            </span>
            <span className="ja-years-value">{show(y[pick]!)}</span>
          </li>
        ))}
      </ol>
    </figure>
  )
}

/**
 * Data/IT ads the employer posted per year (features.py `hiring`): the archives from 2021 (the 2020 archive has no organisation numbers) and the
 * store after them. The current year is marked as not complete and never compared.
 */
export function HiringYears({
  hiring,
  partial,
}: {
  hiring: [string, number][]
  partial: string
}) {
  const rows = hiring.slice(hiring.findIndex(([, n]) => n > 0))
  if (rows.length === 0 || rows.every(([, n]) => n === 0)) return null
  const full = rows.filter(([y]) => y !== partial)
  const [before, after] = full.slice(-2)
  const change =
    before && after && before[1] ? (after[1] - before[1]) / before[1] : null
  const top = Math.max(...rows.map(([, n]) => n), 1)
  return (
    <figure className="ja-years ja-brick-chart" data-series="hiring">
      <figcaption className="ja-label">
        {l('Data/IT ads per year', 'Data/IT-annonser per år')}
        {change != null &&
          ` · ${change >= 0 ? '+' : '−'}${Math.abs(Math.round(change * 100))} % ${before[0]}–${after[0]}`}
      </figcaption>
      <ol>
        {rows.map(([year, n]) => (
          <li key={year} data-partial={year === partial || undefined}>
            <span className="ja-years-label">{year}</span>
            <span className="ja-years-track">
              <span
                className="ja-years-bar"
                style={{
                  inlineSize: `${Math.max((n / top) * 100, n > 0 ? 3 : 0)}%`,
                }}
              />
            </span>
            <span className="ja-years-value">
              {n.toLocaleString('sv-SE')}
              {year === partial && ` (${l('so far', 'hittills')})`}
            </span>
          </li>
        ))}
      </ol>
    </figure>
  )
}

export default function CompanyYears({ years }: { years: CompanyYear[] }) {
  const staff = years.filter((y) => y.employees != null)
  const [before, after] = staff.slice(-2)
  const change =
    before && after && before.employees
      ? (after.employees! - before.employees) / before.employees
      : null
  return (
    <div className="ja-company-years">
      <p className="ja-label">
        {l('From its annual reports', 'Ur årsredovisningarna')}
        {change != null &&
          ` · ${l('employees', 'anställda')} ${change >= 0 ? '+' : '−'}${Math.abs(Math.round(change * 100))} % ${before.year_end.slice(0, 4)}–${after.year_end.slice(0, 4)}`}
      </p>
      {SERIES.map(([key, name, show]) => (
        <Bars key={key} years={years} pick={key} name={name} show={show} />
      ))}
    </div>
  )
}

/**
 * Notices of redundancy in the employer's industry (its SNI 2025 section), people per month, from
 * Arbetsförmedlingen: the industry's figure, never the employer's own, and said so.
 */
export function IndustryVarsel({
  name,
  months,
  counts,
}: {
  name: string
  months: string[]
  counts: Record<string, number>
}) {
  const shown = months.filter((m) => counts[m] != null)
  if (shown.length === 0) return null
  const top = Math.max(...shown.map((m) => counts[m]), 1)
  const total = shown.reduce((sum, m) => sum + counts[m], 0)
  return (
    <figure className="ja-months ja-brick-months" data-series="varsel">
      <div className="ja-months-head">
        <span className="ja-label">
          {l(`Industry layoffs (${name})`, `Branschvarsel (${name})`)}
        </span>
        <span className="ja-months-peak">
          {l(
            `Peak ${top.toLocaleString('sv-SE')}/mo`,
            `Topp ${top.toLocaleString('sv-SE')}/mån`,
          )}
        </span>
      </div>
      <div className="ja-months-bars" aria-hidden="true">
        {shown.map((m) => (
          <span
            key={m}
            className="ja-month-col"
            data-empty={counts[m] === 0 || undefined}
            style={{
              blockSize: `${counts[m] > 0 ? Math.max((counts[m] / top) * 100, 6) : 3}%`,
            }}
            title={`${m}: ${counts[m]}`}
          />
        ))}
      </div>
      <div className="ja-months-axis" aria-hidden="true">
        <span>{shown[0]}</span>
        <span>{shown.at(-1)}</span>
      </div>
      <figcaption className="ja-label">
        {l(
          `${total.toLocaleString('sv-SE')} people in all (${shown[0]} to ${shown.at(-1)}). The industry's figure, not the employer's.`,
          `${total.toLocaleString('sv-SE')} personer totalt (${shown[0]} till ${shown.at(-1)}). Branschens siffra, inte arbetsgivarens.`,
        )}
        <span className="visually-hidden">
          {': ' + shown.map((m) => `${m} ${counts[m]}`).join(', ')}
        </span>
      </figcaption>
    </figure>
  )
}
