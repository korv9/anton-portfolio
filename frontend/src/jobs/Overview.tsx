/**
 * Overview (#jobbricks): a minimalist, interactive typographic index of the Swedish tech job
 * market. Large clickable headings replace redundant CTAs; every role row, seniority mark,
 * source row, employer row, CV example and contract leads directly into the live product.
 */
import { useDeferredValue, useMemo, useState } from 'react'
import { l } from '../i18n'
import { ToneMark, toneName, TONES, Wall } from './BrickMarks'
import type { StoredCv } from './cvParser'
import { TONE_LEVEL } from './FilterRows'
import { buildGroups, MISSING_GROUP } from './grouping'
import { day as shortDay, num } from './labels'
import {
  expTone,
  type Employers,
  type Feature,
  type Organisations,
  type Row,
} from './model'
import { newJobs, type Cutoff } from './newJobs'
import { isStackMatch, openUniqueVacancies } from './newMatches'
import {
  contractExamples,
  EXAMPLE_PROFILE,
  matchExample,
  sourceSplit,
  tonesOf,
  topEmployers,
} from './overviewData'
import {
  hasSavedFilters,
  PREF_FILTERS,
  type UserPreferences,
} from './preferences'
import {
  DEFAULT_QUERY,
  search as searchRows,
  type Query,
  type SourceKind,
} from './query'
import './overview.css'

type Choice = Pick<Query, 'role' | 'level' | 'place'>

type Props = {
  /** Null until every file that adds jobs has answered, so no number changes after it is shown. */
  rows: Row[] | null
  /** A source did not load, so the jobs are not all of them and cannot be compared by source. */
  partial: boolean
  /** Why the ads could not be read. */
  failed: string
  onRetry: () => void
  orgs: Organisations | null
  employers: Employers | null
  features: Feature[]
  today: string
  now: Date
  cutoff: Cutoff | null
  prefs: UserPreferences
  cv: StoredCv | null
  phone: boolean
  query: Query
  onChoose: (choice: Partial<Choice>) => void
  /** Opens the jobs with exactly these filters. */
  onJobs: (filters: Partial<Query>, all?: boolean) => void
  onCv: () => void
  onEmployers: () => void
  onUpcoming: () => void
  onOpenAd: (id: string) => void
  onEmployer: (org: string) => void
  onContract: (publication: string, org: string) => void
}

/** Shared brick scale across rows: up to ~32 bricks for the longest bar. */
const onePerBrick = (longest: number) =>
  [1, 2, 3, 4, 5, 10, 20, 50, 100].find((n) => longest / n <= 32) ?? 200

/** Lightweight horizontal staggered brick bar for a single source bucket. */
function SourceBar({
  count,
  max,
  kind,
}: {
  count: number
  max: number
  kind: SourceKind
}) {
  const columns = 28
  const bricks =
    count > 0
      ? Math.max(1, Math.round((count / Math.max(1, max)) * columns))
      : 0
  const d = useMemo(() => {
    let path = ''
    for (let i = 0; i < bricks; i++) {
      const x = i * 20
      path += `M${x} 0h18v6h-18z`
    }
    return path
  }, [bricks])
  return (
    <svg
      className="ov-source-bar"
      viewBox={`0 0 ${columns * 20} 6`}
      preserveAspectRatio="none"
      aria-hidden="true"
    >
      {d && <path data-source={kind} d={d} />}
    </svg>
  )
}

export default function Overview({
  rows: released,
  partial,
  failed,
  onRetry,
  orgs,
  employers,
  features,
  today,
  now,
  cutoff,
  prefs,
  cv,
  phone,
  onJobs,
  onCv,
  onEmployers,
  onUpcoming,
  onOpenAd,
  onEmployer,
  onContract,
}: Props) {
  // Defer heavy aggregation so touch interactions remain immediate on mobile.
  const rows = useDeferredValue(released)
  const loaded = rows !== null
  const jobs = useMemo(() => (rows ? openUniqueVacancies(rows) : []), [rows])
  const ready = jobs.length > 0
  const later = useDeferredValue(jobs)
  const settled = later.length > 0

  const split = useMemo(() => sourceSplit(jobs), [jobs])
  const roles = useMemo(
    () =>
      buildGroups(jobs, 'role', 'none', 'size').map((g) =>
        g.key === MISSING_GROUP
          ? { ...g, label: l('Role not stated', 'Ej angiven roll') }
          : g,
      ),
    [jobs],
  )
  const visibleRoles = phone ? roles.slice(0, 6) : roles.slice(0, 8)
  const rolePer = onePerBrick(visibleRoles[0]?.count ?? 0)

  const [profile, own] = cv?.profile.skills.length
    ? [cv.profile, true]
    : [EXAMPLE_PROFILE, false]
  const example = useMemo(
    () => (settled ? matchExample(later, profile) : null),
    [settled, later, profile],
  )

  const top = useMemo(
    () => topEmployers(later, employers, 5),
    [later, employers],
  )
  const topPer = onePerBrick(top[0]?.jobs.length ?? 0)

  const contracts = useMemo(
    () => contractExamples(later, orgs, features, 3),
    [later, orgs, features],
  )
  const [contractIdx, setContractIdx] = useState(0)
  const shownContract = contracts[contractIdx] ?? contracts[0]

  // Returning visitor: saved filters or stack.
  const filters = hasSavedFilters(prefs)
  const returning = filters || prefs.stack.length > 0
  const freshCount = useMemo(() => {
    if (!returning || !rows || !ready) return 0
    const saved = { ...DEFAULT_QUERY }
    for (const k of PREF_FILTERS) saved[k] = prefs[k]
    const mine = filters
      ? searchRows(rows, saved, today)
      : jobs.filter((r) => isStackMatch(r, prefs.stack))
    return newJobs(mine, cutoff ? 'visit' : '7', now, cutoff).total
  }, [returning, filters, rows, ready, jobs, prefs, today, now, cutoff])

  const openNewMatches = () =>
    onJobs({
      ...(filters
        ? Object.fromEntries(PREF_FILTERS.map((k) => [k, prefs[k]]))
        : {}),
      view: 'new',
      feed: filters ? 'mine' : 'stack',
      since: cutoff ? 'visit' : '',
    })

  const openSavedOrAll = () =>
    returning && filters
      ? onJobs(Object.fromEntries(PREF_FILTERS.map((k) => [k, prefs[k]])))
      : onJobs({}, true)

  const sourceBuckets: { kind: SourceKind; label: string; count: number }[] = [
    {
      kind: 'outside',
      label: l('Outside Platsbanken', 'Utanför Platsbanken'),
      count: split.outside,
    },
    {
      kind: 'board',
      label: l('Only Platsbanken', 'Endast Platsbanken'),
      count: split.board,
    },
    {
      kind: 'both',
      label: l('Both', 'Båda'),
      count: split.both,
    },
  ]
  const maxSource = Math.max(1, split.outside, split.board, split.both)

  return (
    <div
      className="ja-overview"
      // Safari does not focus a clicked button, and Back returns to the one in focus.
      onClickCapture={(e) =>
        (e.target as Element)
          .closest<HTMLElement>('button, a')
          ?.focus({ preventScroll: true })
      }
    >
      {/* 1. Opening: New matches (returning with fresh items) + Explore jobs + Interactive roles */}
      <section className="ov-section ov-opening" aria-labelledby="ov-title">
        {returning && ready && freshCount > 0 ? (
          <div className="ov-return-head">
            <h2 id="ov-title" className="ov-h-xl">
              <button
                type="button"
                className="ov-heading"
                onClick={openNewMatches}
              >
                {l('New matches', 'Nya matchningar')}{' '}
                <span className="ov-count-accent">· {num(freshCount)}</span>
              </button>
            </h2>
            <p className="ov-sub-action">
              <button
                type="button"
                className="ov-heading ov-h-md"
                onClick={openSavedOrAll}
              >
                {l('Explore jobs', 'Utforska jobb')}
              </button>
            </p>
          </div>
        ) : (
          <div className="ov-first-head">
            <h2 id="ov-title" className="ov-h-xl">
              <button
                type="button"
                className="ov-heading"
                onClick={openSavedOrAll}
              >
                {l('Explore jobs', 'Utforska jobb')}
              </button>
            </h2>
            <p className="ov-lead">
              {l(
                'Tech jobs across Sweden, including opportunities outside Platsbanken.',
                'Techjobb i hela Sverige, även utanför Platsbanken.',
              )}
            </p>
          </div>
        )}

        {failed ? (
          <div className="ov-failed" role="alert">
            <p>
              {l(
                'The jobs could not be loaded right now.',
                'Jobben kunde inte laddas just nu.',
              )}
            </p>
            <button type="button" className="ov-retry" onClick={onRetry}>
              {l('Try again', 'Försök igen')}
            </button>
          </div>
        ) : loaded ? (
          ready ? (
            <>
              {partial && (
                <p className="ov-note" role="status">
                  {l(
                    'Some sources could not be loaded, so not all jobs are shown.',
                    'Några källor kunde inte laddas, så alla jobb visas inte.',
                  )}
                </p>
              )}

              <ul
                className="ov-roles"
                aria-label={l('Open jobs by role', 'Öppna jobb per roll')}
              >
                {visibleRoles.map((g) => (
                  <li key={g.key}>
                    <button
                      type="button"
                      className="ov-role-row"
                      onClick={() => onJobs({ role: g.key })}
                    >
                      <span className="ov-row-label">{g.label}</span>
                      <span className="ov-row-count">{num(g.count)}</span>
                      <Wall tones={g.tones} rows={2} per={rolePer} />
                    </button>
                  </li>
                ))}
              </ul>

              <div className="ov-role-meta">
                <ul
                  className="ov-legend"
                  aria-label={l('Filter by seniority', 'Filtrera på nivå')}
                >
                  {TONES.map(([tone]) => (
                    <li key={tone}>
                      <button
                        type="button"
                        className="ov-tone-btn"
                        onClick={() => onJobs({ level: TONE_LEVEL[tone] })}
                      >
                        <ToneMark tone={tone} />
                        <span>{toneName(tone)}</span>
                      </button>
                    </li>
                  ))}
                </ul>
                <p className="ov-scale">
                  {rolePer === 1
                    ? l('1 brick = 1 job', '1 bricka = 1 jobb')
                    : l(
                        `1 brick ≈ ${rolePer} jobs`,
                        `1 bricka ≈ ${rolePer} jobb`,
                      )}
                </p>
              </div>
            </>
          ) : (
            <p className="ov-note">
              {l('No open jobs right now.', 'Inga öppna jobb just nu.')}
            </p>
          )
        ) : (
          <div className="ov-skeleton" aria-busy="true" aria-hidden="true" />
        )}
      </section>

      {/* 2. Data source coverage */}
      {ready && !partial && (
        <section className="ov-section" aria-labelledby="ov-sources">
          <h2 id="ov-sources" className="ov-h-lg">
            <button
              type="button"
              className="ov-heading"
              onClick={() => onJobs({}, true)}
            >
              {l(
                `${num(jobs.length)} open jobs`,
                `${num(jobs.length)} öppna jobb`,
              )}
            </button>
          </h2>
          <p className="ov-lead">
            {l(
              `${num(split.outside)} found outside Platsbanken.`,
              `${num(split.outside)} hittade utanför Platsbanken.`,
            )}
          </p>
          <ul
            className="ov-sources"
            aria-label={l('Jobs by source', 'Jobb per källa')}
          >
            {sourceBuckets.map((b) => (
              <li key={b.kind}>
                <button
                  type="button"
                  className="ov-source-row"
                  onClick={() => onJobs({ source: b.kind })}
                >
                  <span className="ov-row-label">{b.label}</span>
                  <span className="ov-row-count">{num(b.count)}</span>
                  <SourceBar count={b.count} max={maxSource} kind={b.kind} />
                </button>
              </li>
            ))}
          </ul>
        </section>
      )}

      {/* 3. CV matching */}
      {example && (
        <section className="ov-section" aria-labelledby="ov-cv">
          <h2 id="ov-cv" className="ov-h-lg">
            <button type="button" className="ov-heading" onClick={onCv}>
              {l('Match your CV', 'Matcha ditt CV')}
            </button>
          </h2>
          <p className="ov-lead">
            {l(
              'See which jobs match your skills.',
              'Se vilka jobb som matchar dina kompetenser.',
            )}
          </p>
          <div className="ov-cv-example">
            <button
              type="button"
              className="ov-ad-link"
              onClick={() => onOpenAd(example.row.ad.id)}
            >
              <span className="ov-ad-title">{example.row.ad.headline}</span>
              <span className="ov-ad-meta">
                {[example.row.ad.employer, example.row.ad.municipality]
                  .filter(Boolean)
                  .join(' · ')}
              </span>
            </button>
            <p className="ov-cv-score">
              {l(
                `${example.result.score}% match`,
                `${example.result.score} % matchning`,
              )}
            </p>
            <div className="ov-cv-skills">
              <p className="ov-cv-matched">
                {example.result.matchedRequired.join(', ')}
              </p>
              <p className="ov-cv-missing">
                {l('Missing:', 'Saknas:')}{' '}
                {example.result.missingRequired.join(', ')}
              </p>
            </div>
            <p className="ov-note">
              {own
                ? l('Your saved CV', 'Ditt sparade CV')
                : l('Example profile', 'Exempelprofil')}
            </p>
          </div>
        </section>
      )}

      {/* 4. Employer intelligence */}
      {top.length > 0 && (
        <section className="ov-section" aria-labelledby="ov-employers">
          <h2 id="ov-employers" className="ov-h-lg">
            <button type="button" className="ov-heading" onClick={onEmployers}>
              {l('Explore employers', 'Utforska arbetsgivare')}
            </button>
          </h2>
          <p className="ov-lead">
            {l(
              'See who’s hiring and what they work with.',
              'Se vilka som anställer och vad de arbetar med.',
            )}
          </p>
          <ul
            className="ov-employers"
            aria-label={l(
              'Employers with open tech jobs',
              'Arbetsgivare med öppna techjobb',
            )}
          >
            {top.map(({ org, name, jobs: open }) => (
              <li key={org}>
                <button
                  type="button"
                  className="ov-employer-row"
                  onClick={() => onEmployer(org)}
                >
                  <span className="ov-row-label">{name}</span>
                  <span className="ov-row-count">{num(open.length)}</span>
                  <Wall tones={tonesOf(open)} rows={2} per={topPer} />
                </button>
              </li>
            ))}
          </ul>
          <p className="ov-scale ov-employer-scale">
            {topPer === 1
              ? l('1 brick = 1 job', '1 bricka = 1 jobb')
              : l(`1 brick ≈ ${topPer} jobs`, `1 bricka ≈ ${topPer} jobb`)}
          </p>
        </section>
      )}

      {/* 5. Upcoming & public contracts */}
      {settled && orgs && (
        <section className="ov-section" aria-labelledby="ov-upcoming">
          <h2 id="ov-upcoming" className="ov-h-lg">
            <button type="button" className="ov-heading" onClick={onUpcoming}>
              {l('Upcoming', 'Kommande')}
            </button>
          </h2>
          <p className="ov-lead">
            {l(
              'Discover potential opportunities through public contracts.',
              'Upptäck möjliga uppdrag via offentliga avtal.',
            )}
          </p>
          {shownContract && (
            <div className="ov-contract-example">
              {contracts.length > 1 && (
                <div
                  className="ov-tabs"
                  role="group"
                  aria-label={l('Recent contracts', 'Aktuella avtal')}
                >
                  {contracts.map((c, i) => (
                    <button
                      key={c.org}
                      type="button"
                      aria-pressed={c === shownContract}
                      onClick={() => setContractIdx(i)}
                    >
                      {c.supplier.name}
                    </button>
                  ))}
                </div>
              )}

              <button
                type="button"
                className="ov-contract-title"
                lang="sv"
                onClick={() =>
                  onContract(
                    shownContract.award.publication_number,
                    shownContract.org,
                  )
                }
              >
                {shownContract.award.title?.replaceAll('/', '/\u200b')}
              </button>

              <p className="ov-contract-meta">
                <button
                  type="button"
                  className="ov-inline-link"
                  onClick={() => onEmployer(shownContract.org)}
                >
                  {shownContract.supplier.name}
                </button>
                {' · '}
                {shortDay(shownContract.award.published)}{' '}
                {shownContract.award.published.slice(0, 4)}
                {shownContract.shared.length > 0 &&
                  ` · ${shownContract.shared.join(', ')}`}
              </p>

              <ul
                className="ov-related"
                aria-label={l('Related open jobs', 'Relaterade öppna jobb')}
              >
                {shownContract.jobs.slice(0, 3).map((r) => (
                  <li key={r.ad.id}>
                    <button type="button" onClick={() => onOpenAd(r.ad.id)}>
                      <ToneMark tone={expTone(r.facts)} />
                      <span>{r.ad.headline}</span>
                    </button>
                  </li>
                ))}
              </ul>

              <p className="ov-note">
                {l(
                  'Same supplier and technology. The ads do not state they belong to the contract.',
                  'Samma leverantör och teknik. Annonserna anger inte att de hör till avtalet.',
                )}
              </p>
            </div>
          )}
        </section>
      )}

      {/* 6. Data Platform */}
      {(settled || failed) && (
        <section
          className="ov-section ov-platform"
          aria-labelledby="ov-platform"
        >
          <h2 id="ov-platform" className="ov-h-lg">
            <a className="ov-heading" href="#platform">
              Data Platform
            </a>
          </h2>
          <p className="ov-lead">
            {l(
              'Explore the data behind jobBricks.',
              'Utforska datan bakom jobBricks.',
            )}
          </p>
        </section>
      )}
    </div>
  )
}
