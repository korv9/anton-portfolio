/**
 * Overview (#jobbricks): what jobBricks does, shown with today's data. The title and the actions
 * need no data. On wide screens one brick wall stays in place through the first three sections and
 * rearranges; on a phone each section has its own small wall.
 * What is shown comes from overviewData.ts; every link leads into the views of the same page.
 */
import {
  useDeferredValue,
  useEffect,
  useMemo,
  useRef,
  useState,
  type ReactNode,
} from 'react'
import { l } from '../i18n'
import { repo } from '../platform/model'
import { scrollToElement } from '../ui/scrollTo'
import { ToneMark, toneName, TONES, Wall } from './BrickMarks'
import BrickStage, { type Scene } from './BrickStage'
import type { StoredCv } from './cvParser'
import { formatSekCompact } from './employerMatch'
import { TONE_LEVEL } from './FilterRows'
import { buildGroups, classifyRow, MISSING_GROUP } from './grouping'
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
  awardCount,
  contractExamples,
  EXAMPLE_PROFILE,
  matchExample,
  perBrick,
  sourceSplit,
  TONE_ORDER,
  tonesOf,
  topEmployers,
  valley,
  type Tower,
} from './overviewData'
import {
  hasSavedFilters,
  PREF_FILTERS,
  type UserPreferences,
} from './preferences'
import {
  DEFAULT_QUERY,
  daysBetween,
  search as searchRows,
  type Query,
} from './query'
import { ROLE_KEYS, roleName, rolesOf } from './roles'
import { ALL_SWEDEN } from './scope'
import { useJsTheme } from './theme'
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

const ROLES: [string, [string, string]][] = [
  ['data_engineer', ['Data engineering', 'Data engineering']],
  [
    'data_analyst,analytics_engineer,bi_developer',
    ['Analytics & BI', 'Analys & BI'],
  ],
  ['ml_engineer,data_scientist', ['AI & ML', 'AI & ML']],
  ['systems_developer', ['Software', 'Systemutveckling']],
  ['frontend_developer', ['Frontend', 'Frontend']],
  ['devops_cloud', ['Cloud & DevOps', 'Moln & DevOps']],
  ['security', ['Cybersecurity', 'IT-säkerhet']],
]
const PLACES: [string, [string, string]][] = [
  ['Stockholm', ['Stockholm', 'Stockholm']],
  ['Göteborg', ['Gothenburg', 'Göteborg']],
  ['Malmö', ['Malmö', 'Malmö']],
]
/** Walls that are compared share one scale: about 30 bricks for the longest, two rows on a phone. */
const onePerBrick = (longest: number) =>
  [1, 2, 3, 4, 5, 10, 20, 50, 100].find((n) => longest / n <= 30) ?? 200

const STORY = ['start', 'sources', 'match'] as const
type Chapter = (typeof STORY)[number]

function Go({
  onClick,
  href,
  quiet,
  children,
}: {
  onClick?: () => void
  href?: string
  quiet?: boolean
  children: ReactNode
}) {
  const className = quiet ? 'ov-go is-quiet' : 'ov-go'
  const external = href?.startsWith('https:')
  const inner = (
    <>
      {children} <span aria-hidden="true">{external ? '↗' : '→'}</span>
    </>
  )
  return href ? (
    <a
      className={className}
      href={href}
      {...(external ? { target: '_blank', rel: 'noreferrer' } : {})}
    >
      {inner}
    </a>
  ) : (
    <button type="button" className={className} onClick={onClick}>
      {inner}
    </button>
  )
}

/** One row of choices: a few in the open, the rest in the browser's own list. */
function Choices({
  label,
  value,
  all,
  options,
  more = [],
  moreLabel,
  onPick,
}: {
  label: string
  value: string
  all: string
  options: [string, string][]
  more?: [string, string][]
  moreLabel?: string
  onPick: (value: string) => void
}) {
  // Anything chosen elsewhere, on the map or in a link, is shown and stays chosen here too.
  const other = value && !options.some(([k]) => k === value)
  const listed = more.some(([k]) => k === value)
  return (
    <div className="ov-choices" role="group" aria-label={label}>
      <span className="ov-choices-name">{label}</span>
      <div>
        {[['', all] as [string, string], ...options].map(([key, name]) => (
          <button
            key={key}
            type="button"
            aria-pressed={value === key}
            onClick={() => onPick(key)}
          >
            {name}
          </button>
        ))}
        {(more.length > 0 || other) && (
          <select
            aria-label={`${label}: ${moreLabel ?? l('more', 'fler')}`}
            data-chosen={Boolean(other) || undefined}
            value={other ? value : ''}
            onChange={(e) => e.target.value && onPick(e.target.value)}
          >
            <option value="">{moreLabel ?? l('More', 'Fler')}</option>
            {other && !listed && (
              <option value={value}>{l('Your own choice', 'Eget val')}</option>
            )}
            {more.map(([k, name]) => (
              <option key={k} value={k}>
                {name}
              </option>
            ))}
          </select>
        )}
      </div>
    </div>
  )
}

const ToneKey = () => (
  <ul className="ov-key">
    {TONES.map(([tone]) => (
      <li key={tone}>
        <ToneMark tone={tone} />
        {toneName(tone)}
      </li>
    ))}
  </ul>
)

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
  query,
  onChoose,
  onJobs,
  onCv,
  onEmployers,
  onUpcoming,
  onOpenAd,
  onEmployer,
  onContract,
}: Props) {
  const [theme] = useJsTheme()
  const story = useRef<HTMLDivElement>(null)
  const [chapter, setChapter] = useState<Chapter>('start')
  const [merged, setMerged] = useState(true)

  // Reading the files, merging the ads and the sections below the wall are three pieces of work, so
  // that a slow phone answers a touch between them.
  const rows = useDeferredValue(released)
  const jobs = useMemo(() => (rows ? openUniqueVacancies(rows) : []), [rows])
  const ready = jobs.length > 0
  const later = useDeferredValue(jobs)
  const settled = later.length > 0
  const cap = phone ? 320 : 1200
  const per = perBrick(jobs.length, cap)
  const split = useMemo(() => sourceSplit(jobs), [jobs])
  const awards = useMemo(() => awardCount(orgs), [orgs])

  const { role, level, place } = query
  const chosen = Boolean(role || level || (place && place !== ALL_SWEDEN))
  const matching = useMemo(
    () =>
      chosen && rows
        ? searchRows(rows, { ...DEFAULT_QUERY, role, level, place }, today)
        : jobs,
    [rows, jobs, chosen, role, level, place, today],
  )
  const places = useMemo(() => {
    const n = new Map<string, number>()
    for (const { ad } of jobs)
      if (ad.municipality)
        n.set(ad.municipality, (n.get(ad.municipality) ?? 0) + 1)
    return [...n]
      .filter(([p]) => !PLACES.some(([k]) => k === p))
      .sort((a, b) => b[1] - a[1] || a[0].localeCompare(b[0], 'sv'))
      .slice(0, 40)
      .map(([p]): [string, string] => [p, p])
  }, [jobs])

  const roles = useMemo(
    () =>
      buildGroups(jobs, 'role', 'none', 'size').map((g) =>
        g.key === MISSING_GROUP
          ? { ...g, label: l('Role not stated', 'Ej angiven roll') }
          : g,
      ),
    [jobs],
  )
  const rolePer = onePerBrick(roles[0]?.count ?? 0)
  const scenes = useMemo((): Record<Chapter, Scene> => {
    const towers = roles.map((g): Tower => ({
      key: g.key,
      label: g.label,
      count: g.count,
      parts: TONE_ORDER.map((t) => [t, g.tones[t]]),
    }))
    const lit = tonesOf(matching)
    const names = {
      board: l('Only on Platsbanken', 'Bara på Platsbanken'),
      both: l('On both', 'På båda'),
      outside: l('Only outside Platsbanken', 'Bara utanför Platsbanken'),
    }
    const outsideAds = split.ads - split.boardAds
    return {
      start: {
        towers: valley(towers),
        per,
        columns: 5,
        from: 0.025,
        to: 0.975,
        height: 0.62,
      },
      sources: {
        towers: merged
          ? (['board', 'both', 'outside'] as const).map((k) => ({
              key: k,
              label: names[k],
              count: split[k],
              parts: [[k, split[k]]],
            }))
          : [
              {
                key: 'board',
                label: l('Ads on Platsbanken', 'Annonser på Platsbanken'),
                count: split.boardAds,
                parts: [['board', split.boardAds]],
              },
              {
                key: 'outside',
                label: l(
                  'Ads on career pages and other sites',
                  'Annonser på karriärsidor och andra sajter',
                ),
                count: outsideAds,
                parts: [['outside', outsideAds]],
              },
            ],
        per,
        columns: phone ? 7 : merged ? 13 : 20,
        from: phone ? 0 : 0.46,
        to: phone ? 1 : 0.965,
        height: phone ? 0.96 : 0.74,
      },
      match: {
        towers: TONE_ORDER.map((t) => ({
          key: t,
          label: toneName(t),
          count: lit[t],
          parts: [[t, lit[t]]],
        })),
        per: perBrick(matching.length, cap),
        // Few jobs get larger bricks, so a narrow choice still is a wall.
        columns: Math.max(
          3,
          Math.min(
            phone ? 5 : 10,
            Math.ceil(Math.sqrt(Math.max(...Object.values(lit)) * 0.6)),
          ),
        ),
        from: phone ? 0 : 0.5,
        to: phone ? 1 : 0.965,
        height: phone ? 0.96 : 0.74,
      },
    }
  }, [roles, matching, split, merged, phone, per, cap])

  // The section that has passed two thirds of the way up the window decides what the wall shows.
  useEffect(() => {
    if (phone || !story.current) return
    const observer = new IntersectionObserver(
      (entries) => {
        for (const e of entries)
          if (e.isIntersecting)
            setChapter((e.target as HTMLElement).dataset.chapter as Chapter)
      },
      { rootMargin: '-64% 0px -36% 0px' },
    )
    for (const el of story.current.querySelectorAll('[data-chapter]'))
      observer.observe(el)
    return () => observer.disconnect()
  }, [phone, ready, partial])

  const [profile, own] = cv?.profile.skills.length
    ? [cv.profile, true]
    : [EXAMPLE_PROFILE, false]
  const example = useMemo(
    () =>
      settled
        ? (matchExample(matching, profile) ?? matchExample(later, profile))
        : null,
    [settled, matching, later, profile],
  )
  const concrete = useMemo(
    () =>
      new Set(features.filter((f) => f.kind !== 'practice').map((f) => f.name)),
    [features],
  )
  const top = useMemo(() => topEmployers(later, employers), [later, employers])
  const topPer = onePerBrick(top[0]?.jobs.length ?? 0)
  const [employer, setEmployer] = useState<string | null>(null)
  const openEmployer = employer ?? top[0]?.org
  const contracts = useMemo(
    () => contractExamples(later, orgs, features),
    [later, orgs, features],
  )
  const [contract, setContract] = useState(0)
  const shownContract = contracts[contract] ?? contracts[0]

  // Saved filters or technologies, known before any file has loaded, mean a returning reader.
  const filters = hasSavedFilters(prefs)
  const returning = filters || prefs.stack.length > 0
  const back = useMemo(() => {
    if (!returning || !rows || !ready) return null
    const saved = { ...DEFAULT_QUERY }
    for (const k of PREF_FILTERS) saved[k] = prefs[k]
    const mine = filters
      ? searchRows(rows, saved, today)
      : jobs.filter((r) => isStackMatch(r, prefs.stack))
    const fresh = newJobs(mine, cutoff ? 'visit' : '7', now, cutoff)
    const found = [...fresh.days.flatMap((d) => d.rows), ...fresh.undated]
    const kept = rows.filter((r) => r.mine === 'saved')
    return {
      fresh: fresh.total,
      junior: found.filter((d) => expTone(d.row.facts) === 'junior').length,
      saved: kept.length,
      soon: kept.filter((r) => {
        const left = daysBetween(today, r.ad.application_deadline)
        return left != null && left >= 0 && left <= 7
      }).length,
    }
  }, [returning, filters, rows, ready, jobs, prefs, today, now, cutoff])

  const showNew = () =>
    onJobs({
      ...(filters
        ? Object.fromEntries(PREF_FILTERS.map((k) => [k, prefs[k]]))
        : {}),
      view: 'new',
      feed: filters ? 'mine' : 'stack',
      since: cutoff ? 'visit' : '',
    })

  const wall = (at: Chapter) =>
    phone && (
      <BrickStage scene={scenes[at]} theme={theme} className={`is-${at}`} />
    )
  const scale = (n: number) =>
    n === 1
      ? l('One brick is one job.', 'En bricka är ett jobb.')
      : l(`One brick is about ${n} jobs.`, `En bricka är ungefär ${n} jobb.`)

  const stats: [string, string][] = back
    ? ([
        [
          num(back.fresh),
          cutoff
            ? l('new for you since your last visit', 'nya för dig sedan sist')
            : l('new for you in 7 days', 'nya för dig på 7 dagar'),
        ],
        [num(back.junior), l('of them junior', 'av dem juniora')],
        [
          num(back.saved),
          back.soon
            ? l(
                `saved, ${num(back.soon)} closing within 7 days`,
                `sparade, ${num(back.soon)} stänger inom 7 dagar`,
              )
            : l('saved jobs', 'sparade jobb'),
        ],
      ].filter(([n], i) => i === 0 || n !== '0') as [string, string][])
    : [
        [num(jobs.length), l('open tech jobs', 'öppna techjobb')],
        ...(partial
          ? []
          : ([
              [
                num(split.outside),
                l(
                  'of them not found on Platsbanken',
                  'av dem hittade vi inte på Platsbanken',
                ),
              ],
            ] as [string, string][])),
        ...(awards.notices
          ? [
              [
                num(awards.notices),
                l(
                  `public IT contracts awarded since ${awards.since}`,
                  `offentliga IT-avtal tilldelade sedan ${awards.since}`,
                ),
              ] as [string, string],
            ]
          : []),
      ]

  return (
    <div
      className="ja-overview"
      data-scene={chapter}
      // Safari does not focus a clicked button, and Back returns to the one in focus.
      onClickCapture={(e) =>
        (e.target as Element)
          .closest<HTMLElement>('button, a')
          ?.focus({ preventScroll: true })
      }
    >
      <div ref={story} className="ov-story">
        {!phone && (
          <div className="ov-track">
            <div className="ov-pinned">
              <BrickStage scene={scenes[chapter]} theme={theme} />
            </div>
          </div>
        )}

        <section
          data-chapter="start"
          className="ov-hero"
          aria-labelledby="ov-title"
        >
          <h2 id="ov-title" className="ov-title">
            {returning ? (
              l('Welcome back.', 'Välkommen tillbaka.')
            ) : (
              <>
                {l('Find jobs.', 'Hitta jobb.')}
                <br />
                {l('See what’s coming.', 'Se vad som väntar.')}
              </>
            )}
          </h2>
          {!returning && (
            <p className="ov-lead">
              {l(
                'Swedish tech jobs from Platsbanken, company career pages and other job sites. Match them to your skills, and see which employers have just won public contracts.',
                'Svenska techjobb från Platsbanken, företagens karriärsidor och andra jobbsajter. Matcha dem mot det du kan och se vilka arbetsgivare som nyss vunnit offentliga avtal.',
              )}
            </p>
          )}
          <div className="ov-actions">
            {back ? (
              <>
                {back.fresh > 0 && (
                  <Go onClick={showNew}>
                    {l('View new matches', 'Visa nya matchningar')}
                  </Go>
                )}
                <Go
                  quiet={back.fresh > 0}
                  onClick={() =>
                    onJobs(
                      Object.fromEntries(
                        PREF_FILTERS.map((k) => [k, prefs[k]]),
                      ),
                    )
                  }
                >
                  {l('Continue exploring', 'Fortsätt utforska')}
                </Go>
                <button
                  type="button"
                  className="ov-text"
                  onClick={() =>
                    scrollToElement(document.querySelector('.ov-chapter'))
                  }
                >
                  {l('What jobBricks does', 'Vad jobBricks gör')}
                </button>
              </>
            ) : (
              <>
                <Go onClick={() => onJobs({ role, level, place })}>
                  {l('Explore jobs', 'Utforska jobb')}
                </Go>
                <Go quiet onClick={onCv}>
                  {l('Match my CV', 'Matcha mitt CV')}
                </Go>
              </>
            )}
          </div>
          {failed ? (
            <div className="ov-failed" role="alert">
              <p>
                {l(
                  'The jobs could not be loaded right now.',
                  'Jobben kunde inte laddas just nu.',
                )}
              </p>
              <button type="button" className="ov-text" onClick={onRetry}>
                {l('Try again', 'Försök igen')}
              </button>
            </div>
          ) : (
            <dl className="ov-stats" aria-busy={!ready}>
              {ready
                ? stats.map(([value, name]) => (
                    <div key={name}>
                      <dt>{name}</dt>
                      <dd>{value}</dd>
                    </div>
                  ))
                : [0, 1, 2].map((i) => <div key={i} aria-hidden="true" />)}
            </dl>
          )}
          {ready && partial && (
            <p className="ov-note" role="status">
              {l(
                'Some sources could not be loaded, so there are more jobs than shown here.',
                'Några källor kunde inte laddas, så det finns fler jobb än de som visas här.',
              )}
            </p>
          )}
          {ready && phone && (
            <ul className="ov-roles">
              {roles.slice(0, 6).map((g) => (
                <li key={g.key}>
                  <span>{g.label}</span> <b>{num(g.count)}</b>
                  <Wall tones={g.tones} rows={2} per={rolePer} />
                </li>
              ))}
            </ul>
          )}
          {ready && (
            <div className="ov-caption">
              <p>
                {phone
                  ? l('The largest roles.', 'De största rollerna.')
                  : l('Open jobs by role.', 'Öppna jobb per roll.')}{' '}
                {scale(phone ? rolePer : per)}
              </p>
              <ToneKey />
            </div>
          )}
        </section>

        {ready && (
          <>
            {!partial && (
              <section
                data-chapter="sources"
                className="ov-chapter"
                aria-labelledby="ov-sources"
              >
                <div className="ov-copy">
                  <h2 id="ov-sources">
                    {l('More than one job board.', 'Mer än en jobbsajt.')}
                  </h2>
                  <p>
                    {l(
                      `Many employers only advertise on their own site. We read those pages too, and ${num(split.outside)} of the open jobs were found only there or on other job sites.`,
                      `Många arbetsgivare annonserar bara på sin egen sajt. Vi läser de sidorna också, och ${num(split.outside)} av de öppna jobben fanns bara där eller på andra jobbsajter.`,
                    )}
                  </p>
                  <div
                    className="ov-steps"
                    role="group"
                    aria-label={l('Duplicates', 'Dubbletter')}
                  >
                    <button
                      type="button"
                      aria-pressed={!merged}
                      onClick={() => setMerged(false)}
                    >
                      <b>{num(split.ads)}</b>{' '}
                      {l('ads as published', 'annonser som de publicerats')}
                    </button>
                    <button
                      type="button"
                      aria-pressed={merged}
                      onClick={() => setMerged(true)}
                    >
                      <b>{num(jobs.length)}</b>{' '}
                      {l(
                        'jobs once the same job is counted once',
                        'jobb när samma jobb räknas en gång',
                      )}
                    </button>
                  </div>
                  {wall('sources')}
                  <Go onClick={() => onJobs({}, true)}>
                    {l('Explore all jobs', 'Utforska alla jobb')}
                  </Go>
                </div>
              </section>
            )}

            <section
              data-chapter="match"
              className="ov-chapter"
              aria-labelledby="ov-match"
            >
              <div className="ov-copy">
                <h2 id="ov-match">
                  {l(
                    'Find your place in the market.',
                    'Hitta din plats på marknaden.',
                  )}
                </h2>
                <Choices
                  label={l('Role', 'Roll')}
                  value={role}
                  all={l('All', 'Alla')}
                  options={ROLES.map(([k, name]) => [k, l(...name)])}
                  more={ROLE_KEYS.filter(
                    (k) => !ROLES.some(([r]) => r === k),
                  ).map((k) => [k, roleName(k)])}
                  onPick={(v) => onChoose({ role: v })}
                />
                <Choices
                  label={l('Level', 'Nivå')}
                  value={level}
                  all={l('All', 'Alla')}
                  options={TONE_ORDER.slice(0, 3).map((t) => [
                    TONE_LEVEL[t],
                    toneName(t),
                  ])}
                  onPick={(v) => onChoose({ level: v })}
                />
                <Choices
                  label={l('Location', 'Ort')}
                  value={place === ALL_SWEDEN ? '' : place}
                  all={l('All of Sweden', 'Hela Sverige')}
                  options={PLACES.map(([k, name]) => [k, l(...name)])}
                  more={places}
                  onPick={(v) => onChoose({ place: v })}
                />
                {wall('match')}
                <p className="ov-note">{scale(scenes.match.per)}</p>
                <p className="visually-hidden" role="status">
                  {l(
                    `${num(matching.length)} jobs match`,
                    `${num(matching.length)} jobb matchar`,
                  )}
                </p>
                <div className="ov-actions">
                  {matching.length ? (
                    <Go onClick={() => onJobs({ role, level, place }, !chosen)}>
                      {l(
                        `Explore ${num(matching.length)} ${matching.length === 1 ? 'job' : 'jobs'}`,
                        `Utforska ${num(matching.length)} jobb`,
                      )}
                    </Go>
                  ) : (
                    <p>
                      {l(
                        'No open job matches all three.',
                        'Inget öppet jobb matchar alla tre.',
                      )}
                    </p>
                  )}
                  {chosen && (
                    <button
                      type="button"
                      className="ov-text"
                      onClick={() =>
                        onChoose({ role: '', level: '', place: '' })
                      }
                    >
                      {l('Clear', 'Rensa')}
                    </button>
                  )}
                </div>
              </div>
            </section>
          </>
        )}
      </div>

      {example && (
        <section className="ov-row" aria-labelledby="ov-cv">
          <div className="ov-copy">
            <h2 id="ov-cv">
              {l('See how well you fit.', 'Se hur väl du passar.')}
            </h2>
            <p>
              {l(
                'Add your CV and every job shows which of its technologies you know, which are missing and whether the level fits. The file is read in your browser, and no account is needed.',
                'Lägg in ditt CV så visar varje jobb vilka tekniker du kan, vilka som saknas och om nivån stämmer. Filen läses i din webbläsare och du behöver inget konto.',
              )}
            </p>
            <Go onClick={onCv}>{l('Match my CV', 'Matcha mitt CV')}</Go>
          </div>
          <div className="ov-example">
            <p className="ov-note">
              {own
                ? l(
                    'Compared with your saved CV',
                    'Jämfört med ditt sparade CV',
                  )
                : l(
                    'Example with a made-up profile: mid-level data engineer in Stockholm',
                    'Exempel med en påhittad profil: data engineer på mellannivå i Stockholm',
                  )}
            </p>
            <button
              type="button"
              className="ov-job"
              onClick={() => onOpenAd(example.row.ad.id)}
            >
              <span>{example.row.ad.headline}</span>
              <small>
                {[example.row.ad.employer, example.row.ad.municipality]
                  .filter(Boolean)
                  .join(' · ')}
              </small>
            </button>
            <dl className="ov-fit">
              <div>
                <dt>
                  {l(
                    'Asked for, in the profile',
                    'Efterfrågas, finns i profilen',
                  )}
                </dt>
                <dd>{example.result.matchedRequired.join(', ')}</dd>
              </div>
              <div>
                <dt>{l('Asked for, missing', 'Efterfrågas, saknas')}</dt>
                <dd>{example.result.missingRequired.join(', ')}</dd>
              </div>
              <div>
                <dt>{l('Level in the ad', 'Nivå i annonsen')}</dt>
                <dd>{toneName(expTone(example.row.facts))}</dd>
              </div>
              <div>
                <dt>
                  {own
                    ? l('Match', 'Matchning')
                    : l('Match in the example', 'Matchning i exemplet')}
                </dt>
                <dd>
                  {l(`${example.result.score}%`, `${example.result.score} %`)}
                </dd>
              </div>
            </dl>
          </div>
        </section>
      )}

      {settled && orgs && (
        <section className="ov-contracts" aria-labelledby="ov-upcoming">
          <h2 id="ov-upcoming">
            {l('See beyond today’s job ads.', 'Se längre än dagens annonser.')}
          </h2>
          <p>
            {l(
              'When a public authority awards an IT contract, the supplier is named. Follow new awards to find employers whose coming work may suit you.',
              'När en myndighet tilldelar ett IT-avtal blir det offentligt vem som vann. Följ nya avtal och hitta arbetsgivare vars kommande arbete kan passa dig.',
            )}
          </p>
          {shownContract && (
            <>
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
                      onClick={() => setContract(i)}
                    >
                      {c.supplier.name}
                    </button>
                  ))}
                </div>
              )}
              <ol className="ov-chain" key={shownContract.org}>
                <li>
                  <h3>{l('Contract', 'Avtal')}</h3>
                  <p className="ov-chain-name" lang="sv">
                    {shownContract.award.title?.replaceAll('/', '/\u200b')}
                  </p>
                  <p>
                    {[
                      shownContract.award.buyer,
                      l(
                        `published ${shortDay(shownContract.award.published)} ${shownContract.award.published.slice(0, 4)}`,
                        `publicerat ${shortDay(shownContract.award.published)} ${shownContract.award.published.slice(0, 4)}`,
                      ),
                    ]
                      .filter(Boolean)
                      .join(', ')}
                  </p>
                  <Go
                    quiet
                    onClick={() =>
                      onContract(
                        shownContract.award.publication_number,
                        shownContract.org,
                      )
                    }
                  >
                    {l('View contract', 'Visa avtalet')}
                  </Go>
                </li>
                <li>
                  <h3>
                    {(shownContract.award.winners ?? 1) > 1
                      ? l(
                          `One of ${shownContract.award.winners} suppliers`,
                          `En av ${shownContract.award.winners} leverantörer`,
                        )
                      : l('Supplier', 'Leverantör')}
                  </h3>
                  <p className="ov-chain-name">{shownContract.supplier.name}</p>
                  <p>
                    {hiringText(
                      employers?.employers[shownContract.org]?.hiring,
                    )}
                  </p>
                  <Go quiet onClick={() => onEmployer(shownContract.org)}>
                    {l('Explore employer', 'Visa arbetsgivaren')}
                  </Go>
                </li>
                <li>
                  <h3>
                    {l(
                      `Its open jobs that also name ${shownContract.shared.join(', ')}`,
                      `Dess öppna jobb som också nämner ${shownContract.shared.join(', ')}`,
                    )}
                  </h3>
                  <ul className="ov-related">
                    {shownContract.jobs.slice(0, 3).map((r) => (
                      <li key={r.ad.id}>
                        <button type="button" onClick={() => onOpenAd(r.ad.id)}>
                          <ToneMark tone={expTone(r.facts)} />
                          <span>{r.ad.headline}</span>
                        </button>
                      </li>
                    ))}
                  </ul>
                  {shownContract.jobs.length > 3 && (
                    <p>
                      {l(
                        `and ${num(shownContract.jobs.length - 3)} more`,
                        `och ${num(shownContract.jobs.length - 3)} till`,
                      )}
                    </p>
                  )}
                </li>
              </ol>
              <p className="ov-note">
                {l(
                  'Contract and supplier come from TED, the EU’s register of public procurement. The jobs are shown because the supplier is the same and the technology is named in both. The ads don’t say that they belong to the contract.',
                  'Avtal och leverantör kommer från TED, EU:s databas för offentlig upphandling. Jobben visas här för att leverantören är densamma och tekniken nämns i båda. Annonserna säger inte att de gäller avtalet.',
                )}
              </p>
            </>
          )}
          <Go onClick={onUpcoming}>
            {l(
              'Explore upcoming opportunities',
              'Utforska kommande möjligheter',
            )}
          </Go>
        </section>
      )}

      {top.length > 0 && (
        <section className="ov-row" aria-labelledby="ov-employers">
          <div className="ov-copy">
            <h2 id="ov-employers">
              {l('Know who’s hiring.', 'Se vem som anställer.')}
            </h2>
            <p>
              {l(
                'Look up what a company does, which roles it has advertised before and what its ads ask for. Here are employers from different industries with many open tech jobs, consultancies and staffing firms left out.',
                'Se vad företaget gör, vilka roller det annonserat tidigare och vad annonserna efterfrågar. Här är arbetsgivare från olika branscher med många öppna techjobb, konsult- och bemanningsföretag oräknade.',
              )}
            </p>
            <p className="ov-note">{scale(topPer)}</p>
            <Go onClick={onEmployers}>
              {l('Explore employers', 'Utforska arbetsgivare')}
            </Go>
          </div>
          <ul className="ov-employers">
            {top.map(({ org, name, employer: e, jobs: open }) => {
              const unfolded = org === openEmployer
              const tones = tonesOf(open)
              const year = e.years?.at(-1)
              const facts: [string, string][] = [
                [
                  l('Most ads in', 'Flest annonser i'),
                  e.municipalities
                    .slice(0, 2)
                    .map(([m]) => m)
                    .join(', '),
                ],
                [l('Junior jobs open', 'Öppna juniorjobb'), num(tones.junior)],
                [
                  l('Has advertised', 'Har annonserat'),
                  [
                    ...new Set(
                      e.roles
                        .flatMap(([r]) => rolesOf(r))
                        .slice(0, 4)
                        .map(roleName),
                    ),
                  ].join(', '),
                ],
                [
                  l('Named in the ads', 'Nämns i annonserna'),
                  e.features
                    .filter(([f]) => concrete.has(f))
                    .slice(0, 5)
                    .map(([f]) => f)
                    .join(', '),
                ],
                [
                  l('Revenue', 'Omsättning'),
                  year?.revenue
                    ? `${formatSekCompact(year.revenue)} (${year.year_end.slice(0, 4)})`
                    : '',
                ],
              ]
              return (
                <li key={org}>
                  <button
                    type="button"
                    className="ov-employer"
                    aria-expanded={unfolded}
                    onClick={() => setEmployer(unfolded ? '' : org)}
                  >
                    <span>
                      {name}
                      <small>
                        {classifyRow(open[0], 'industry', employers).label}
                      </small>
                    </span>
                    <b>
                      {num(open.length)}
                      <span className="visually-hidden">
                        {' '}
                        {l('jobs', 'jobb')}
                      </span>
                    </b>
                    <Wall tones={tones} rows={2} per={topPer} />
                  </button>
                  {unfolded && (
                    <div className="ov-employer-facts">
                      <dl>
                        {facts
                          .filter(([, value]) => value)
                          .map(([name, value]) => (
                            <div key={name}>
                              <dt>{name}</dt>
                              <dd>{value}</dd>
                            </div>
                          ))}
                      </dl>
                      <Go quiet onClick={() => onEmployer(org)}>
                        {l('View profile', 'Visa profil')}
                      </Go>
                    </div>
                  )}
                </li>
              )
            })}
          </ul>
        </section>
      )}

      {/* Last, so that nothing it holds is moved by a section that comes in above it. */}
      {(settled || failed) && (
        <section className="ov-row ov-hood" aria-labelledby="ov-hood">
          <div className="ov-copy">
            <h2 id="ov-hood">{l('Under the hood.', 'Under huven.')}</h2>
            <p>
              {l(
                'jobBricks runs on a data platform that collects, checks and connects job ads, employer records and public procurement every day.',
                'jobBricks bygger på en dataplattform som varje dag samlar in, kontrollerar och kopplar ihop jobbannonser, företagsuppgifter och offentliga upphandlingar.',
              )}
            </p>
            <div className="ov-actions">
              <Go href="#platform">
                {l('Explore Data Platform', 'Utforska Data Platform')}
              </Go>
              <Go quiet href={repo}>
                {l('View source code', 'Visa källkoden')}
              </Go>
            </div>
          </div>
          <ol className="ov-flow">
            {(
              [
                [
                  l('Sources', 'Källor'),
                  l(
                    'Platsbanken, career pages, job sites, TED, company registers',
                    'Platsbanken, karriärsidor, jobbsajter, TED, företagsregister',
                  ),
                ],
                [
                  l('Validation', 'Kontroll'),
                  l(
                    'Files that break their contract are set aside',
                    'Filer som bryter mot sitt kontrakt läggs åt sidan',
                  ),
                ],
                [
                  l('Deduplication', 'Dubbletter bort'),
                  ready && !partial
                    ? l(
                        `${num(split.ads)} ads become ${num(jobs.length)} jobs`,
                        `${num(split.ads)} annonser blir ${num(jobs.length)} jobb`,
                      )
                    : l(
                        'The same job is counted once',
                        'Samma jobb räknas en gång',
                      ),
                ],
                [
                  l('Employers', 'Arbetsgivare'),
                  l(
                    'Ads are tied to the right legal entity',
                    'Annonser knyts till rätt juridisk person',
                  ),
                ],
                ['jobBricks', l('The views you see here', 'Vyerna du ser här')],
              ] as [string, string][]
            ).map(([name, what]) => (
              <li key={name}>
                <b>{name}</b>
                <span>{what}</span>
              </li>
            ))}
          </ol>
        </section>
      )}
    </div>
  )
}

/** Ads per year as text: what the employer has advertised, not what it will. */
function hiringText(hiring?: [string, number][]) {
  const total = hiring?.reduce((s, [, n]) => s + n, 0) ?? 0
  if (!hiring || !total)
    return l(
      'No earlier tech ads recorded',
      'Inga tidigare techannonser registrerade',
    )
  return l(
    `${num(total)} tech ads on Platsbanken since ${hiring[0][0]}`,
    `${num(total)} techannonser på Platsbanken sedan ${hiring[0][0]}`,
  )
}
