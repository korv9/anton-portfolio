/**
 * The job board's search: one query read from and written to the address, the list tabs and
 * filters over the joined rows, the count per tab and option, and the day arithmetic behind
 * "12 days left". Pure, so the unit tests run it without a browser.
 */
import {
  CLASSES,
  type Delivered,
  type Row,
  type WorkMode,
  workModeOf,
} from './model.ts'
import { stackFit, stackOf } from './stack.ts'
import {
  ALL_SWEDEN,
  inProfile,
  isCounty,
  PROFILE_KEYS,
  profileOf,
  rowInPlace,
} from './scope.ts'

/** The list tabs: every ad in the role and place, and the reader's three marks. */
export const LISTS = ['all', 'saved', 'applied', 'closed'] as const
export type List = (typeof LISTS)[number]
export const LEVELS = ['early_career', 'junior', 'not_senior'] as const
export const HIRES = ['direct', 'intermediary'] as const
export const WORKS = ['remote', 'hybrid', 'onsite'] as const
export const CLEARANCES = ['1'] as const
/** Days back the watch views look (new positions and contracts); none is 90. `days`, as the
 * market view's slicers already use `period`. */
export const PERIODS = ['30', '90', '365'] as const

export type Query = {
  q: string
  list: List
  /** A municipality, a county ("Stockholms län") or `sverige`; none is Stockholms län (scope.ts). */
  place: string
  /** A role profile of scope.ts (data_engineer); none is every role. */
  role: string
  level: string
  /** Features of features.json the ad must all name, comma-separated, e.g. Python,Databricks. */
  skill: string
  /** intermediary: posted by a consultancy or staffing firm; direct: not known to be one. */
  hire: string
  /** The reader's own stack, comma-separated (stack.ts). */
  stack: string
  /**
   * One legal entity's organisation number (organisations.json): its ads under every name they are
   * written with. The employer panel and Upcoming roles link with it; an old link with the name in
   * `q` still searches the text.
   */
  org: string
  /** Work arrangement: remote, hybrid or onsite (features.json facts.work_mode / facts.remote). */
  work: string
  /** '1' to exclude ads requiring security clearance or citizenship. */
  no_clearance: string
  /** Days back the watch views look: 30, 90 or 365. */
  days: string
}
/** The filters that narrow a list. */
export const FACETS = [
  'skill',
  'hire',
  'place',
  'role',
  'level',
  'work',
  'no_clearance',
] as const
export type Facet = (typeof FACETS)[number]

export const DEFAULT_QUERY: Query = {
  q: '',
  list: 'all',
  place: '',
  role: '',
  level: '',
  skill: '',
  hire: '',
  stack: '',
  org: '',
  work: '',
  no_clearance: '',
  days: '',
}
const KEYS = Object.keys(DEFAULT_QUERY) as (keyof Query)[]
/** Old technology keys and the ones that replaced them (Fabric became Microsoft Fabric on 2026-12-03). */
const RENAMED: Record<string, string> = { Fabric: 'Microsoft Fabric' }
const CLOSED: Partial<Record<keyof Query, readonly string[]>> = {
  list: LISTS,
  level: LEVELS,
  hire: HIRES,
  work: WORKS,
  no_clearance: CLEARANCES,
  days: PERIODS,
}

/**
 * Unknown values fall back to the default, so an edited or old link still opens a list. A place
 * is checked against the loaded rows; before they load it is kept as written. An old link's
 * `list=good` (removed) opens every ad.
 */
export function parseQuery(
  params: URLSearchParams,
  all: Row[] = [],
  list: List = DEFAULT_QUERY.list,
): Query {
  const out = { ...DEFAULT_QUERY, list } as Record<keyof Query, string>
  for (const k of KEYS) {
    const v = params.get(k)?.trim()
    if (v && (!CLOSED[k] || CLOSED[k]!.includes(v))) out[k] = v
  }
  // An organisation number typed in the search finds that legal entity, with or without ads.
  const typed = out.q.replace(/^(\d{6})-?(\d{4})$/, '$1$2')
  if (!out.org && /^[2-9]\d{9}$/.test(typed)) [out.org, out.q] = [typed, '']
  if (!/^[2-9]\d{9}$/.test(out.org)) out.org = DEFAULT_QUERY.org
  // An old link's role category is its profile now; `place=remote` is the work form.
  out.role = profileOf(out.role)
  if (out.place === 'remote') [out.place, out.work] = ['', 'remote']
  const known = (p: string) =>
    p === ALL_SWEDEN ||
    all.some((r) => (isCounty(p) ? r.ad.region : r.ad.municipality) === p)
  if (out.place && all.length && !known(out.place))
    out.place = DEFAULT_QUERY.place
  // A technology renamed in the vocabulary keeps its old links (technology_patterns.csv).
  out.skill = stackOf(out.skill)
    .map((s) => RENAMED[s] ?? s)
    .join(',')
  if (out.skill && all.length)
    out.skill = stackOf(out.skill)
      .filter((s) => all.some((r) => r.features?.includes(s)))
      .join(',')
  return out as Query
}

/** The address for a query: defaults are left out; other parameters (ad, tab) are kept. */
export function queryParams(
  base: URLSearchParams,
  q: Query,
  list: List = DEFAULT_QUERY.list,
) {
  const params = new URLSearchParams(base)
  const defaults = { ...DEFAULT_QUERY, list }
  for (const k of KEYS) {
    if (q[k] && q[k] !== defaults[k]) params.set(k, q[k])
    else params.delete(k)
  }
  return params
}

export const isFiltered = (q: Query) =>
  Boolean(q.q.trim()) ||
  Boolean(q.org) ||
  FACETS.some((f) => q[f] !== DEFAULT_QUERY[f])

/** Whole days from a to b, both YYYY-MM-DD at the start; null when either is missing. */
export function daysBetween(a?: string | null, b?: string | null) {
  if (!a || !b) return null
  const day = (s: string) => Date.parse(s.slice(0, 10) + 'T00:00:00Z')
  const d = (day(b) - day(a)) / 86_400_000
  return Number.isNaN(d) ? null : Math.round(d)
}

/** Today in Stockholm, where JobTech's local times are written. */
export const today = (now = new Date()) =>
  new Intl.DateTimeFormat('sv-SE', { timeZone: 'Europe/Stockholm' }).format(now)

/** Whether a row is in a list tab. */
function inList(r: Row, list: List) {
  return list === 'all' || r.mine === list
}

const rowWorkMode = (r: Row): WorkMode | undefined =>
  r.work_mode ?? workModeOf(r.facts, r.ad.workplace_model)

const rowClearance = (r: Row): boolean =>
  Boolean(r.clearance ?? r.facts?.clearance)

/** Whether a row passes one filter of the query. */
function passes(r: Row, f: Facet, q: Query): boolean {
  // The place has a default (Stockholms län), so an empty place is a place too.
  if (f === 'place') return rowInPlace(r, q.place)
  const v = q[f]
  if (!v) return true
  if (f === 'work') return rowWorkMode(r) === v
  if (f === 'no_clearance') return !rowClearance(r)
  if (f === 'role') return inProfile(r.facts?.role, v)
  if (f === 'skill')
    return stackOf(v).every((s) => Boolean(r.features?.includes(s)))
  if (f === 'hire') return (v === 'intermediary') === Boolean(r.intermediary)
  // level: junior is the ad's own junior wording; not_senior has no senior title and states at
  // most two years, so an ad that names no years does not pass.
  const s = r.facts
  if (!s) return false
  const minY = s.years_min ?? s.years
  if (v === 'early_career')
    return (
      s.experience_level === 'junior' ||
      (!s.senior && (Boolean(s.junior) || (minY != null && minY <= 2)))
    )
  return v === 'junior'
    ? Boolean(s.junior)
    : !s.senior && minY != null && minY <= 2
}

/** Free text over the title, employer, occupation and the skills the ad names. */
function haystack(r: Row) {
  return [
    r.ad.headline,
    r.ad.employer,
    r.ad.occupation ?? '',
    ...(r.features ?? []),
  ]
    .join(' ')
    .toLocaleLowerCase()
}

function textPasses(r: Row, words: string[]) {
  if (!words.length) return true
  const text = haystack(r)
  return words.every((w) => text.includes(w))
}
const wordsOf = (q: Query) =>
  q.q.toLocaleLowerCase().split(/\s+/).filter(Boolean)

// With a stack, fit first (strong, possible, stretch, outside; more of the ad covered first),
// then the nearest deadline (none last).
function fit(r: Row, stack: string[]) {
  const own = stack.length ? stackFit(r, stack) : null
  return own
    ? CLASSES.indexOf(own.class) * 100 - (own.score ?? own.have.length)
    : 999
}
const byFit = (stack: string[]) => (a: Row, b: Row) =>
  fit(a, stack) - fit(b, stack) ||
  (a.ad.application_deadline ?? '9999').localeCompare(
    b.ad.application_deadline ?? '9999',
  )

/** The rows that pass the text and the filters, in any list. */
function filtered(all: Row[], q: Query, except?: Facet) {
  const words = wordsOf(q)
  return all.filter(
    (r) =>
      (!q.org || r.ad.organisation_number === q.org) &&
      textPasses(r, words) &&
      // One employer's ads are all shown, whatever the role and place chosen (both stay in the URL).
      FACETS.every(
        (f) =>
          f === except ||
          (q.org && (f === 'place' || f === 'role')) ||
          passes(r, f, q),
      ),
  )
}

/** The saved, applied and closed lists hold every marked ad, whatever the role and place, so a
 * saved job is found again after the scope changed. */
const scopeFor = (q: Query, list: List): Query =>
  list === 'all' ? q : { ...q, place: ALL_SWEDEN, role: '' }

export function search(all: Row[], q: Query): Row[] {
  return filtered(all, scopeFor(q, q.list))
    .filter((r) => inList(r, q.list))
    .sort(byFit(stackOf(q.stack)))
}

/** How many rows each list tab holds with the search and filters kept. */
export function listCounts(all: Row[], q: Query) {
  return Object.fromEntries(
    LISTS.map((l) => [
      l,
      filtered(all, scopeFor(q, l)).filter((r) => inList(r, l)).length,
    ]),
  ) as Record<List, number>
}

/**
 * For each filter, how many rows of the current list each option would leave with every other
 * filter kept: the count shown next to an option is the number of ads choosing it gives.
 */
export function facetCounts(all: Row[], q: Query) {
  const out = {} as Record<Facet, Map<string, number>>
  for (const f of FACETS) {
    const counts = new Map<string, number>()
    const add = (k: string) => counts.set(k, (counts.get(k) ?? 0) + 1)
    // A technology adds to the ones chosen, so its count keeps them: ads that name them all and it.
    for (const r of filtered(all, q, f === 'skill' ? undefined : f)) {
      if (!inList(r, q.list)) continue
      if (f === 'place') {
        add(ALL_SWEDEN)
        if (r.ad.region) add(r.ad.region)
        if (r.ad.municipality) add(r.ad.municipality)
      } else if (f === 'role') {
        for (const k of PROFILE_KEYS) if (inProfile(r.facts?.role, k)) add(k)
      } else if (f === 'work') {
        const mode = rowWorkMode(r)
        if (mode) add(mode)
      } else if (f === 'no_clearance') {
        if (!rowClearance(r)) add('1')
      } else if (f === 'skill') {
        for (const s of r.features ?? []) add(s)
      } else if (f === 'hire') {
        add(r.intermediary ? 'intermediary' : 'direct')
      } else {
        for (const v of LEVELS) if (passes(r, f, { ...q, level: v })) add(v)
      }
    }
    out[f] = counts
  }
  return out
}

/**
 * The run is scheduled hourly, but GitHub has started it every 2.4 to 5.7 hours; past sla.fresh_within
 * of job_assistant in platform/orchestration/pipeline.yml the board says the sync may have stopped.
 */
export const STALE_HOURS = 8

const STOCKHOLM_FMT = new Intl.DateTimeFormat('en-CA', {
  timeZone: 'Europe/Stockholm',
  year: 'numeric',
  month: '2-digit',
  day: '2-digit',
  hour: '2-digit',
  minute: '2-digit',
  second: '2-digit',
  hour12: false,
})

function stockholmWallMs(ms: number): number {
  const parts = STOCKHOLM_FMT.formatToParts(new Date(ms))
  const get = (t: string) => Number(parts.find((p) => p.type === t)?.value ?? 0)
  return Date.UTC(
    get('year'),
    get('month') - 1,
    get('day'),
    get('hour') % 24,
    get('minute'),
    get('second'),
  )
}

/** Parses an ISO timestamp, treating offset-free timestamps (like state.fetched_until) as Europe/Stockholm. */
export function parseTimestamp(iso: string | null | undefined): number {
  const s = (iso ?? '').trim()
  if (!s) return NaN
  if (/(?:Z|[+-]\d{2}:?\d{2})$/i.test(s) || !s.includes('T'))
    return Date.parse(s)
  const guess = Date.parse(s + 'Z')
  if (Number.isNaN(guess)) return NaN
  const first = guess - (stockholmWallMs(guess) - guess)
  return first - (stockholmWallMs(first) - guess)
}

export function syncAge(
  timestamp: string | null | undefined,
  now: Date,
): number | null {
  const t = parseTimestamp(timestamp)
  return Number.isNaN(t) ? null : (now.getTime() - t) / 3_600_000
}

/** Last fetched data timestamp (status.fetched_until), falling back to ads.generated_at if unavailable. */
export function freshnessAt(data: Pick<Delivered, 'ads' | 'status'>): string {
  return data.status?.fetched_until || data.ads.generated_at
}

export function isStale(
  data: Pick<Delivered, 'ads' | 'status'>,
  now: Date,
  staleHours = STALE_HOURS,
): boolean {
  const hours = syncAge(freshnessAt(data), now)
  return hours != null && hours > staleHours
}

/**
 * The lead: the first lines up to about 250 characters, never past the first blank line (ads
 * often run their whole text as one paragraph). The rest is everything after it.
 */
export function splitLead(text: string): [string, string] {
  const lines = text.trim().split('\n')
  let n = 0
  let len = 0
  while (n < lines.length && len < 250 && (n === 0 || lines[n].trim()))
    len += lines[n++].length
  return [lines.slice(0, n).join('\n'), lines.slice(n).join('\n').trim()]
}
