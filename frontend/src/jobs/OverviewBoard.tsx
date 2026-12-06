/**
 * Focused Overview landing board:
 *   Left column: Interactive daily Market Pulse bar chart (default: Junior / Early career this
 *   month) with Seniority & Place slicers. Clicking any day bar lists the matching ads published
 *   that day directly beneath the chart.
 *   Right column: Compact, searchable, paginated Open Ads table with seniority proportion strip.
 */
import { useMemo, useState } from 'react'
import { l } from '../i18n'
import type { Delivered, Mine, Row } from './data'
import { day, expLabel, expTone } from './labels'
import type { Tab } from './Filters'
import NewMatchesHero from './NewMatchesHero'
import type { UserPreferences } from './preferences'

type PulseLevel = 'junior' | 'all' | 'senior'
type AdFilter = 'all' | 'early' | 'flexible' | 'saved'
const PAGE_SIZE = 10

type Props = {
  data: Delivered
  rows: Row[]
  day: string
  prefs: UserPreferences
  onPrefs: (next: UserPreferences) => void
  prefsSynced: boolean
  owner: boolean
  onOpenAd: (id: string) => void
  onMark: (id: string, mark: Mine | undefined) => void
  onViewMatches: () => void
  onSignIn: () => void
  onOpenEmployer: (orgNumber: string) => void
  onSkill: (skill: string) => void
  onTab: (tab: Tab) => void
}

function isJunior(r: Row): boolean {
  const f = r.facts
  if (!f) return false
  if (f.experience_level) return f.experience_level === 'junior'
  const minY = f.years_min ?? f.years
  return !f.senior && (Boolean(f.junior) || (minY != null && minY <= 2))
}

function isSenior(r: Row): boolean {
  const f = r.facts
  if (!f) return false
  if (f.experience_level) return f.experience_level === 'senior'
  const minY = f.years_min ?? f.years
  return Boolean(f.senior || (minY != null && minY >= 5))
}

export default function OverviewBoard({
  data,
  rows,
  day: todayDay,
  prefs,
  onPrefs,
  prefsSynced,
  owner,
  onOpenAd,
  onMark,
  onViewMatches,
  onSignIn,
  onTab,
}: Props) {
  const [pulseLevel, setPulseLevel] = useState<PulseLevel>('junior')
  const [pulsePlace, setPulsePlace] = useState<string>('')
  const [pickedDay, setPickedDay] = useState<string | null>(null)

  const [adFilter, setAdFilter] = useState<AdFilter>('all')
  const [adQuery, setAdQuery] = useState('')
  const [page, setPage] = useState(0)

  const openRows = useMemo(
    () =>
      rows
        .filter((r) => !r.ad.removed_at)
        .sort((a, b) =>
          (b.ad.published ?? '').localeCompare(a.ad.published ?? ''),
        ),
    [rows],
  )

  // Top cities for the quick Place slicer.
  const topPlaces = useMemo(() => {
    const counts = new Map<string, number>()
    for (const r of openRows) {
      const m = r.ad.municipality
      if (m) counts.set(m, (counts.get(m) ?? 0) + 1)
    }
    return [...counts.entries()]
      .sort((a, b) => b[1] - a[1])
      .slice(0, 8)
      .map(([name]) => name)
  }, [openRows])

  // Latest month present in the dataset (e.g. "2026-12"), or last 30 days if early in month.
  const pulseRows = useMemo(() => {
    return openRows.filter((r) => {
      if (pulseLevel === 'junior' && !isJunior(r)) return false
      if (pulseLevel === 'senior' && !isSenior(r)) return false
      if (pulsePlace && r.ad.municipality !== pulsePlace) return false
      return true
    })
  }, [openRows, pulseLevel, pulsePlace])

  // Day-by-day series over the last 30 calendar days from the newest published ad.
  const dailySeries = useMemo(() => {
    const byDay = new Map<string, Row[]>()
    for (const r of pulseRows) {
      const d = r.ad.published?.slice(0, 10)
      if (!d) continue
      const list = byDay.get(d)
      if (list) list.push(r)
      else byDay.set(d, [r])
    }
    const latestStr =
      openRows[0]?.ad.published?.slice(0, 10) ??
      new Date().toISOString().slice(0, 10)
    const end = new Date(`${latestStr}T12:00:00Z`)
    const days: { date: string; label: string; rows: Row[] }[] = []
    for (let i = 29; i >= 0; i--) {
      const d = new Date(end)
      d.setUTCDate(end.getUTCDate() - i)
      const iso = d.toISOString().slice(0, 10)
      days.push({
        date: iso,
        label: iso.slice(8, 10),
        rows: byDay.get(iso) ?? [],
      })
    }
    return days
  }, [pulseRows, openRows])

  const maxDayCount = Math.max(...dailySeries.map((d) => d.rows.length), 1)
  const monthTotal = dailySeries.reduce((sum, d) => sum + d.rows.length, 0)

  // Default to the most recent day with at least 1 ad when no day is explicitly clicked.
  const activeDay = useMemo(() => {
    if (pickedDay && dailySeries.some((d) => d.date === pickedDay))
      return pickedDay
    for (let i = dailySeries.length - 1; i >= 0; i--) {
      if (dailySeries[i].rows.length > 0) return dailySeries[i].date
    }
    return dailySeries.at(-1)?.date ?? null
  }, [pickedDay, dailySeries])

  const activeDayEntry = dailySeries.find((d) => d.date === activeDay)

  // Seniority breakdown for the right-hand proportion strip.
  const segments = useMemo(() => {
    let early = 0
    let senior = 0
    let other = 0
    for (const r of openRows) {
      if (isJunior(r)) early++
      else if (isSenior(r)) senior++
      else other++
    }
    const total = Math.max(openRows.length, 1)
    const pEarly = Math.round((early / total) * 100)
    const pOther = Math.round((other / total) * 100)
    return {
      early,
      other,
      senior,
      pEarly,
      pOther,
      pSenior: Math.max(0, 100 - pEarly - pOther),
    }
  }, [openRows])

  const filteredAds = useMemo(() => {
    const q = adQuery.trim().toLowerCase()
    return openRows.filter((r) => {
      if (adFilter === 'early' && !isJunior(r)) return false
      if (adFilter === 'flexible') {
        const m = r.work_mode ?? r.facts?.work_mode
        if (m !== 'remote' && m !== 'hybrid') return false
      } else if (adFilter === 'saved' && r.mine !== 'saved') {
        return false
      }
      if (q) {
        const hay =
          `${r.ad.headline} ${r.ad.employer} ${r.ad.municipality ?? ''}`.toLowerCase()
        if (!hay.includes(q)) return false
      }
      return true
    })
  }, [openRows, adFilter, adQuery])

  const totalPages = Math.max(1, Math.ceil(filteredAds.length / PAGE_SIZE))
  const safePage = Math.min(page, totalPages - 1)
  const visibleAds = filteredAds.slice(
    safePage * PAGE_SIZE,
    (safePage + 1) * PAGE_SIZE,
  )

  return (
    <div className="ja-overview">
      <NewMatchesHero
        data={data}
        rows={rows}
        day={todayDay}
        prefs={prefs}
        onPrefs={onPrefs}
        prefsSynced={prefsSynced}
        owner={owner}
        onOpenAd={onOpenAd}
        onMark={onMark}
        onViewAll={onViewMatches}
        onSignIn={onSignIn}
      />
      <div className="ja-ov-split">
        {/* Left column: Interactive Daily Market Pulse + Selected Day Ads */}
        <section className="ja-card ja-pulse-card" aria-labelledby="ov-pulse">
          <div className="ja-card-head">
            <div>
              <h2 id="ov-pulse">{l('Market pulse', 'Marknadspuls')}</h2>
              <p className="ja-pulse-sub">
                {l(
                  'New ads per day (last 30 days). Click any bar to inspect that day.',
                  'Nya annonser per dag (senaste 30 dagarna). Klicka på en stapel för att se dagens annonser.',
                )}
              </p>
            </div>
            <div className="ja-pulse-total">
              <span className="ja-pulse-big">
                {monthTotal.toLocaleString()}
              </span>
              <span className="ja-muted">{l('last 30d', 'senaste 30d')}</span>
            </div>
          </div>

          <div className="ja-pulse-slicers">
            <div
              className="ja-ov-pills"
              role="group"
              aria-label={l('Experience level', 'Erfarenhetsnivå')}
            >
              {(
                [
                  ['junior', ['Junior (0–2 yrs)', 'Junior (0–2 år)']],
                  ['all', ['All levels', 'Alla nivåer']],
                  ['senior', ['Senior (5+ yrs)', 'Senior (5+ år)']],
                ] as [PulseLevel, [string, string]][]
              ).map(([k, label]) => (
                <button
                  key={k}
                  type="button"
                  className="ja-tab"
                  aria-pressed={pulseLevel === k}
                  onClick={() => {
                    setPulseLevel(k)
                    setPickedDay(null)
                  }}
                >
                  {l(...label)}
                </button>
              ))}
            </div>

            <select
              className="ja-pulse-select"
              value={pulsePlace}
              aria-label={l('City', 'Ort')}
              onChange={(e) => {
                setPulsePlace(e.target.value)
                setPickedDay(null)
              }}
            >
              <option value="">{l('All of Sweden', 'Hela Sverige')}</option>
              {topPlaces.map((city) => (
                <option key={city} value={city}>
                  {city}
                </option>
              ))}
            </select>
          </div>

          <div
            className="ja-day-chart"
            data-level={pulseLevel}
            role="group"
            aria-label={l('New ads by day', 'Nya annonser per dag')}
          >
            {dailySeries.map((d) => {
              const count = d.rows.length
              const height =
                count > 0
                  ? Math.max(12, Math.round((count / maxDayCount) * 100))
                  : 4
              const selected = d.date === activeDay
              return (
                <button
                  key={d.date}
                  type="button"
                  className={`ja-day-bar${selected ? ' is-selected' : ''}${count === 0 ? ' is-empty' : ''}`}
                  aria-pressed={selected}
                  title={`${day(d.date)}: ${count} ${l('ads', 'annonser')}`}
                  onClick={() => setPickedDay(d.date)}
                >
                  <span className="ja-day-bar-track">
                    <span
                      className="ja-day-bar-fill"
                      style={{ blockSize: `${height}%` }}
                    />
                  </span>
                  <span className="ja-day-bar-lbl">{d.label}</span>
                </button>
              )
            })}
          </div>

          {activeDayEntry && (
            <div className="ja-day-drill">
              <div className="ja-card-head">
                <h3>
                  {day(activeDayEntry.date)}{' '}
                  <span className="ja-count">
                    {activeDayEntry.rows.length} {l('published', 'publicerade')}
                  </span>
                </h3>
              </div>
              {activeDayEntry.rows.length === 0 ? (
                <p className="ja-muted">
                  {l(
                    'No matching ads published on this day.',
                    'Inga matchande annonser publicerades den här dagen.',
                  )}
                </p>
              ) : (
                <ul className="ja-card-list">
                  {activeDayEntry.rows.slice(0, 8).map((r) => (
                    <li key={r.ad.id}>
                      <button
                        type="button"
                        className="ja-card-row"
                        onClick={() => onOpenAd(r.ad.id)}
                      >
                        <span className="ja-card-row-main">
                          <strong>{r.ad.headline}</strong>
                          <span className="ja-muted">
                            {r.ad.employer}
                            {r.ad.municipality ? ` · ${r.ad.municipality}` : ''}
                            {` · ${expLabel(r.facts)}`}
                          </span>
                        </span>
                        <span className="ja-card-row-meta">
                          {day(r.ad.application_deadline)}
                        </span>
                      </button>
                    </li>
                  ))}
                </ul>
              )}
            </div>
          )}
        </section>

        {/* Right column: Compact Job Ads table */}
        <section className="ja-card ja-ov-table-card" aria-labelledby="ov-ads">
          <div className="ja-card-head">
            <h2 id="ov-ads">{l('Open ads', 'Öppna annonser')}</h2>
            <button
              type="button"
              className="btn-text"
              onClick={() => onTab('')}
            >
              {l('Full desk →', 'Hela tavlan →')}
            </button>
          </div>

          <div className="ja-seg-header">
            <div>
              <span className="ja-label">
                {l('Junior (0–2 yrs)', 'Junior (0–2 år)')}
              </span>
              <strong className="ja-seg-num">{segments.early}</strong>
              <span className="ja-muted">{segments.pEarly}%</span>
            </div>
            <div>
              <span className="ja-label">
                {l('Not specified', 'Ej angiven')}
              </span>
              <strong className="ja-seg-num">{segments.other}</strong>
              <span className="ja-muted">{segments.pOther}%</span>
            </div>
            <div>
              <span className="ja-label">{l('Senior', 'Senior')}</span>
              <strong className="ja-seg-num">{segments.senior}</strong>
              <span className="ja-muted">{segments.pSenior}%</span>
            </div>
          </div>
          <div className="ja-seg-bar ja-seg-tall" aria-hidden="true">
            <span
              style={{
                inlineSize: `${segments.pEarly}%`,
                background: 'var(--data-green)',
              }}
            />
            <span
              style={{
                inlineSize: `${segments.pOther}%`,
                background: 'var(--data-amber)',
              }}
            />
            <span
              style={{
                inlineSize: `${segments.pSenior}%`,
                background: 'var(--data-rose)',
              }}
            />
          </div>

          <div className="ja-ov-toolbar">
            <div className="ja-ov-pills" role="tablist">
              {(
                [
                  ['all', ['All', 'Alla']],
                  ['early', ['Junior', 'Junior']],
                  ['flexible', ['Hybrid / Remote', 'Hybrid / Distans']],
                  ['saved', ['Saved', 'Sparade']],
                ] as [AdFilter, [string, string]][]
              ).map(([k, label]) => (
                <button
                  key={k}
                  type="button"
                  className="ja-tab"
                  aria-pressed={adFilter === k}
                  onClick={() => {
                    setAdFilter(k)
                    setPage(0)
                  }}
                >
                  {l(...label)}
                </button>
              ))}
            </div>
            <input
              type="search"
              className="ja-ov-search"
              value={adQuery}
              onChange={(e) => {
                setAdQuery(e.target.value)
                setPage(0)
              }}
              placeholder={l('Filter list…', 'Filtrera…')}
              aria-label={l('Filter open ads', 'Filtrera öppna annonser')}
            />
          </div>

          <div className="ja-ov-table-wrap">
            <table className="ja-ov-table">
              <thead>
                <tr>
                  <th>{l('Role', 'Roll')}</th>
                  <th>{l('Employer', 'Arbetsgivare')}</th>
                  <th>{l('Experience', 'Erfarenhet')}</th>
                  <th className="num">{l('Deadline', 'Sista dag')}</th>
                </tr>
              </thead>
              <tbody>
                {visibleAds.map((r) => (
                  <tr key={r.ad.id} onClick={() => onOpenAd(r.ad.id)}>
                    <td>
                      <button
                        type="button"
                        className="ja-ov-link"
                        onClick={(e) => {
                          e.stopPropagation()
                          onOpenAd(r.ad.id)
                        }}
                      >
                        {r.ad.headline}
                      </button>
                    </td>
                    <td className="ja-muted">{r.ad.employer}</td>
                    <td>
                      <span className="ja-exp-tag" data-exp={expTone(r.facts)}>
                        {expLabel(r.facts)}
                      </span>
                    </td>
                    <td className="num ja-fact-num">
                      {day(r.ad.application_deadline)}
                    </td>
                  </tr>
                ))}
                {visibleAds.length === 0 && (
                  <tr>
                    <td colSpan={4} className="ja-muted">
                      {l('No ads match this filter.', 'Inga annonser matchar.')}
                    </td>
                  </tr>
                )}
              </tbody>
            </table>
          </div>

          <div className="ja-ov-pager">
            <span className="ja-muted">
              {filteredAds.length.toLocaleString()} {l('ads', 'annonser')}
            </span>
            <div className="ja-ov-pager-btns">
              <button
                type="button"
                className="btn-text"
                disabled={safePage === 0}
                onClick={() => setPage((p) => Math.max(0, p - 1))}
              >
                ‹
              </button>
              <span className="ja-fact-num">
                {safePage + 1} / {totalPages}
              </span>
              <button
                type="button"
                className="btn-text"
                disabled={safePage >= totalPages - 1}
                onClick={() => setPage((p) => Math.min(totalPages - 1, p + 1))}
              >
                ›
              </button>
            </div>
          </div>
        </section>
      </div>
    </div>
  )
}
