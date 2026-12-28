/**
 * The job board's search: one query read from and written to the address, the list tabs and
 * filters over the joined rows, the count per tab and option, and the day arithmetic behind
 * "12 days left". Pure, so the unit tests run it without a browser.
 */
import {
  CLASSES,
  expTone,
  type Delivered,
  type Row,
  type WorkMode,
  workModeOf,
} from './model.ts'
import { splitGraduate } from './preferences.ts'
import { stackFit, stackOf } from './stack.ts'
import {
  compareMatches,
  inPublishedWindow,
  isStackMatch,
  openUniqueVacancies,
} from './newMatches.ts'
import { ALL_SWEDEN, isCounty, rowInPlace } from './scope.ts'
import { parseNaturalQuery, rankByBM25F } from './bm25f.ts'
import { roleKeyOf, rolesOf } from './roles.ts'

/** The list tabs: every ad in the role and place, and the reader's three marks. */
export const LISTS = ['all', 'saved', 'applied', 'closed'] as const
export type List = (typeof LISTS)[number]
export const LEVELS = [
  'junior_0_1',
  'early_career',
  'up_to_3',
  'junior',
  'not_senior',
  'mid',
  'senior',
  'student',
  'unspecified',
] as const
export const HIRES = ['direct', 'intermediary'] as const
export const SOURCES = ['board', 'both', 'outside'] as const
export type SourceKind = (typeof SOURCES)[number]
export const WORKS = ['remote', 'hybrid', 'onsite'] as const
export const CLEARANCES = ['1'] as const
export const VIEWS = ['list', 'map', 'new'] as const
export const MAP_MODES = ['ads', 'contracts', 'employers'] as const
export type MapMode = (typeof MAP_MODES)[number]
export const SKILL_MODES = ['all', 'any'] as const
export const SKILL_STRENGTHS = ['required', 'preferred'] as const
export const GROUP_VALUES = [
  'industry',
  'role',
  'seniority',
  'contract',
  'employer_type',
  'employer',
  'place',
  'match',
] as const
export const SUBGROUP_VALUES = ['none', ...GROUP_VALUES] as const
export const GROUP_SORT_VALUES = ['size', 'name'] as const
/** Days back the watch views look (new positions and contracts); none is 90. `days`, as the
 * market view's slicers already use `period`. */
export const PERIODS = ['30', '90', '365'] as const
export const PUB_WINDOWS = ['1', '7', '30'] as const
export const MATCH_FLAGS = ['1'] as const
/** Whose new jobs: the chosen filters or the reader's stack; none is every job. */
export const FEEDS = ['mine', 'stack'] as const
export const FROM_SOURCES = ['overview'] as const

export type Query = {
  q: string
  list: List
  /** A municipality, a county ("Stockholms län") or `sverige`; none is Stockholms län (scope.ts). */
  place: string
  /** Role keys of roles.ts, comma-separated (data_engineer,security); none is every role. */
  role: string
  /** Any of LEVELS, comma-separated; `unspecified` is ads that state no level. */
  level: string
  /** Features of features.json the ad must name, comma-separated, e.g. Python,Databricks. */
  skill: string
  /** 'any' to match any chosen skill; empty/'all' requires every chosen skill. */
  skill_mode: string
  /** 'required' or 'preferred' to restrict skill matching to those strength buckets; empty = any mention. */
  skill_strength: string
  /** 'list' for single ads on a phone, 'new' for the newest per day; empty/'map' for the brick map. */
  view: string
  /** Map mode when view='map': ''/'ads', 'contracts', or 'employers'. */
  map: string
  /** Main grouping dimension (default: industry). */
  group: string
  /** Optional subgroup dimension (default: seniority, or none if main is seniority). */
  sub: string
  /** Selected group keys to show in List and Map, comma-separated (empty = all). */
  groups: string
  /** Group sort order: 'name' or empty/'size'. */
  gsort: string
  /** Focused group key in Map reading-scale drill-down. */
  focus: string
  /** intermediary: posted by a consultancy or staffing firm; direct: not known to be one. */
  hire: string
  /** Source membership of a unique vacancy: board (only Platsbanken), both, or outside. */
  source: string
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
  /** '1' to restrict to ads that say new graduates may apply, whatever their level. */
  graduate: string
  /** Experimental (Sprint 3.14, feature-flagged): '1' to include junior-friendly non-junior roles. */
  junior_friendly: string
  /** '1' to restrict to ads whose employer has won a public TED IT contract. */
  has_contract: string
  /** Days back the watch views look: 30, 90 or 365. */
  days: string
  /** Published within last N Europe/Stockholm calendar days: '1' (Today), '7', '30'. */
  pub: string
  /** '1' to restrict to stack-eligible matches and sort strongest-first, newest-first. */
  match: string
  /** Return-path hint when opened from Overview ('overview'). */
  from: string
  /** Ad sort order: '' (default fit/deadline), 'deadline' (end date), 'published' (upload date). */
  sort: string
  /** Employer SNI industry section code (e.g. 'J', 'K', 'C', or '__none__'); empty = all. */
  industry: string
  /** New jobs: one of FEEDS, or empty for every job whatever the filters. */
  feed: string
  /** New jobs since: 'visit', '1' (24 hours) or '30' days; empty is 7 days. */
  since: string
  /** What is unfolded on a phone: group keys or days, separated by "|". */
  open: string
}
/** The filters that narrow a list. */
export const FACETS = [
  'skill',
  'hire',
  'source',
  'place',
  'role',
  'level',
  'work',
  'graduate',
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
  skill_mode: '',
  skill_strength: '',
  view: '',
  map: '',
  group: '',
  sub: '',
  groups: '',
  gsort: '',
  focus: '',
  hire: '',
  source: '',
  stack: '',
  org: '',
  work: '',
  graduate: '',
  junior_friendly: '',
  no_clearance: '',
  has_contract: '',
  days: '',
  pub: '',
  match: '',
  from: '',
  sort: '',
  industry: '',
  feed: '',
  since: '',
  open: '',
}
export const levelsOf = (value: string) =>
  value
    .split(',')
    .map((v) => v.trim())
    .filter((v) => (LEVELS as readonly string[]).includes(v))

const KEYS = Object.keys(DEFAULT_QUERY) as (keyof Query)[]
/** Old technology keys and the ones that replaced them (Fabric became Microsoft Fabric on 2026-12-03). */
const RENAMED: Record<string, string> = { Fabric: 'Microsoft Fabric' }
const CLOSED: Partial<Record<keyof Query, readonly string[]>> = {
  list: LISTS,
  hire: HIRES,
  source: SOURCES,
  work: WORKS,
  graduate: CLEARANCES,
  junior_friendly: CLEARANCES,
  no_clearance: CLEARANCES,
  has_contract: CLEARANCES,
  days: PERIODS,
  view: VIEWS,
  map: MAP_MODES,
  skill_mode: SKILL_MODES,
  skill_strength: SKILL_STRENGTHS,
  group: GROUP_VALUES,
  sub: SUBGROUP_VALUES,
  gsort: GROUP_SORT_VALUES,
  pub: PUB_WINDOWS,
  match: MATCH_FLAGS,
  from: FROM_SOURCES,
  sort: ['deadline', 'published', 'cv'] as const,
  feed: FEEDS,
  since: ['visit', '1', '30'],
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
  out.role = rolesOf(out.role).join(',')
  Object.assign(out, splitGraduate(out.level, out.graduate))
  out.level = levelsOf(out.level).join(',')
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
  // Normalize default-equivalent values so URLs stay clean and consistent.
  if (out.map === 'ads') out.map = ''
  if (out.skill_mode === 'all') out.skill_mode = ''
  if (out.gsort === 'size') out.gsort = ''
  const activeGroup = out.group || 'industry'
  if (out.sub === activeGroup) out.sub = 'none'
  if (out.sub === 'seniority' && activeGroup !== 'seniority') out.sub = ''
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
  Boolean(q.groups) ||
  Boolean(q.industry) ||
  Boolean(q.has_contract) ||
  Boolean(q.pub) ||
  Boolean(q.match) ||
  (EARLY_CAREER_ENABLED && Boolean(q.junior_friendly)) ||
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

const rowSkills = (r: Row, strength: string): string[] => {
  if (strength === 'required') return r.required ?? r.facts?.required ?? []
  if (strength === 'preferred') return r.preferred ?? r.facts?.preferred ?? []
  return r.features ?? []
}

/** Canonical source membership of a unique vacancy: matches overviewData.sourceSplit. */
export function sourceOf(r: Row): SourceKind {
  const sources = r.sources ?? []
  const board = sources.filter((s) => s.source === 'platsbanken').length
  if (!board) return 'outside'
  if (board < sources.length) return 'both'
  return 'board'
}

/** Whether a row passes one filter of the query. */
/** Experimental Sprint 3.14 feature flag — disabled by default in production until approved. */
export const EARLY_CAREER_ENABLED =
  import.meta.env?.VITE_ENABLE_EARLY_CAREER === 'true'

/** Independent Sprint 3.14.6 semantic/natural-language BM25F search flag — disabled by default. */
export const SEMANTIC_SEARCH_ENABLED =
  import.meta.env?.VITE_ENABLE_SEMANTIC_SEARCH === 'true'

const JUNIOR_LEVEL_SET = new Set([
  'early_career',
  'junior',
  'junior_0_1',
  'up_to_3',
])

export const hasJuniorLevelSelected = (levelValue: string) =>
  levelsOf(levelValue).some((lvl) => JUNIOR_LEVEL_SET.has(lvl))

function passes(r: Row, f: Facet, q: Query): boolean {
  // The place has a default (Stockholms län), so an empty place is a place too.
  if (f === 'place') return rowInPlace(r, q.place)
  const v = q[f]
  if (!v) return true
  if (f === 'work') return rowWorkMode(r) === v
  if (f === 'no_clearance') return !rowClearance(r)
  if (f === 'graduate') return Boolean(r.facts?.graduate)
  if (f === 'role') return v.split(',').includes(roleKeyOf(r))
  if (f === 'source') return sourceOf(r) === v
  if (f === 'skill') {
    const picked = stackOf(v)
    if (!picked.length) return true
    const pool = rowSkills(r, q.skill_strength)
    return q.skill_mode === 'any'
      ? picked.some((s) => pool.includes(s))
      : picked.every((s) => pool.includes(s))
  }
  if (f === 'hire') return (v === 'intermediary') === Boolean(r.intermediary)
  const pickedLevels = v.split(',')
  if (pickedLevels.some((level) => passesLevel(r, level))) return true
  if (
    EARLY_CAREER_ENABLED &&
    q.junior_friendly === '1' &&
    pickedLevels.some((level) => JUNIOR_LEVEL_SET.has(level)) &&
    expTone(r.facts) !== 'student' &&
    Boolean(r.facts?.early_career)
  ) {
    return true
  }
  return false
}

function passesLevel(r: Row, v: string): boolean {
  // junior_0_1 covers 0–1 yrs and junior jobs that name no years; early_career covers 0–2 yrs; up_to_3 allows non-senior ads marked junior or with lower bound <= 3.
  const s = r.facts
  const tone = expTone(s)
  if (v === 'unspecified') return tone === 'none'
  // A student opportunity is only found as one, never as junior employment.
  if (v === 'student' || tone === 'student') return v === tone
  if (!s) return false
  if (v === 'mid' || v === 'senior') return tone === v
  const minY = s.years_min ?? s.years
  const maxY = s.years_max ?? s.years
  if (v === 'junior_0_1')
    return (
      !s.senior &&
      ((minY == null && tone === 'junior') ||
        (minY != null && minY <= 1 && (maxY == null || maxY <= 3)))
    )
  if (v === 'early_career') return !s.senior && expTone(s) === 'junior'
  if (v === 'up_to_3')
    return !s.senior && (Boolean(s.junior) || (minY != null && minY <= 3))
  return v === 'junior'
    ? Boolean(s.junior)
    : !s.senior && minY != null && minY <= 2 && (maxY == null || maxY <= 3)
}

/** Free text over the title, employer, occupation and the skills the ad names. */
const haystacks = new WeakMap<Row, string>()
function haystack(r: Row) {
  let text = haystacks.get(r)
  if (text !== undefined) return text
  text = [
    r.ad.headline,
    r.ad.employer,
    r.ad.occupation ?? '',
    ...(r.features ?? []),
  ]
    .join(' ')
    .toLocaleLowerCase()
  haystacks.set(r, text)
  return text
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
const byDeadline = (a: Row, b: Row) =>
  (a.ad.application_deadline ?? '9999').localeCompare(
    b.ad.application_deadline ?? '9999',
  )

const byPublished = (a: Row, b: Row) =>
  (b.ad.published ?? '').localeCompare(a.ad.published ?? '')

const byFit = (stack: string[]) => (a: Row, b: Row) =>
  fit(a, stack) - fit(b, stack) || byDeadline(a, b)

const inSearch = (r: Row, q: Query, words: string[]) =>
  (!q.org || r.ad.organisation_number === q.org) && textPasses(r, words)

// One employer's ads are all shown, whatever the role and place chosen (both stay in the URL).
const passesOrOrg = (r: Row, f: Facet, q: Query) =>
  Boolean(q.org && (f === 'place' || f === 'role')) || passes(r, f, q)

/** The rows that pass the text and the filters, in any list. */
function filtered(all: Row[], q: Query) {
  const words = wordsOf(q)
  return all.filter(
    (r) => inSearch(r, q, words) && FACETS.every((f) => passesOrOrg(r, f, q)),
  )
}

/** The saved, applied and closed lists hold every marked ad, whatever the role and place, so a
 * saved job is found again after the scope changed. */
const scopeFor = (q: Query, list: List): Query =>
  list === 'all' ? q : { ...q, place: ALL_SWEDEN, role: '' }

/** Apply all explicit non-text filters (place, role, level, skill, org, list, pub) for hybrid/BM25F retrieval. */
export function filterCandidatePool(
  all: Row[],
  q: Query,
  todayDay = today(),
): Row[] {
  const base =
    q.pub || q.match === '1' || q.list === 'all'
      ? openUniqueVacancies(all)
      : all
  const scoped = scopeFor(q, q.list)
  let pool = base.filter(
    (r) =>
      inList(r, q.list) &&
      (!scoped.org || r.ad.organisation_number === scoped.org) &&
      FACETS.every((f) => passesOrOrg(r, f, scoped)),
  )
  if (q.pub) {
    pool = pool.filter((r) =>
      inPublishedWindow(r.ad.published, q.pub, todayDay),
    )
  }
  if (q.match === '1') {
    const stack = stackOf(q.stack)
    pool = stack.length
      ? pool.filter((r) => Boolean(isStackMatch(r, stack)))
      : []
  }
  return pool
}

export function searchWithBM25F(
  all: Row[],
  q: Query,
  todayDay = today(),
): Row[] {
  const pool = filterCandidatePool(all, q, todayDay)
  if (!q.q.trim()) {
    if (q.sort === 'published') return pool.sort(byPublished)
    if (q.sort === 'deadline') return pool.sort(byDeadline)
    return pool.sort(byFit(stackOf(q.stack)))
  }
  const ranked = rankByBM25F(pool, q.q).map((x) => x.row)
  if (q.sort === 'published') return ranked.sort(byPublished)
  if (q.sort === 'deadline') return ranked.sort(byDeadline)
  return ranked
}

export function search(all: Row[], q: Query, todayDay = today()): Row[] {
  if (
    SEMANTIC_SEARCH_ENABLED &&
    q.q.trim() &&
    parseNaturalQuery(q.q).isNaturalLanguage
  ) {
    return searchWithBM25F(all, q, todayDay)
  }
  const base =
    q.pub || q.match === '1' || q.list === 'all'
      ? openUniqueVacancies(all)
      : all
  const stack = stackOf(q.stack)
  let out = filtered(base, scopeFor(q, q.list)).filter((r) => inList(r, q.list))
  if (q.pub) {
    out = out.filter((r) => inPublishedWindow(r.ad.published, q.pub, todayDay))
  }
  if (q.sort === 'published') return out.sort(byPublished)
  if (q.sort === 'deadline') return out.sort(byDeadline)
  if (q.match === '1') {
    out = stack.length ? out.filter((r) => Boolean(isStackMatch(r, stack))) : []
    return out.sort(compareMatches(stack))
  }
  return out.sort(byFit(stack))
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
  const base = q.list === 'all' ? openUniqueVacancies(all) : all
  const words = wordsOf(q)
  const out = Object.fromEntries(
    FACETS.map((f) => [f, new Map<string, number>()]),
  ) as Record<Facet, Map<string, number>>
  // Each row is tested once: it counts for every filter when it passes them all, and for the one
  // filter it fails when it fails only that one.
  for (const r of base) {
    if (!inList(r, q.list) || !inSearch(r, q, words)) continue
    const failed = FACETS.filter((f) => !passesOrOrg(r, f, q))
    if (failed.length > 1) continue
    for (const f of failed.length ? failed : FACETS) {
      // "Match all" narrows each skill count by the skills already chosen; "match any" does not.
      if (failed.length && f === 'skill' && q.skill_mode !== 'any') continue
      const add = (k: string) => out[f].set(k, (out[f].get(k) ?? 0) + 1)
      if (f === 'place') {
        add(ALL_SWEDEN)
        if (r.ad.region) add(r.ad.region)
        if (r.ad.municipality) add(r.ad.municipality)
      } else if (f === 'role') {
        add(roleKeyOf(r))
      } else if (f === 'source') {
        add(sourceOf(r))
      } else if (f === 'work') {
        const mode = rowWorkMode(r)
        if (mode) add(mode)
      } else if (f === 'no_clearance') {
        if (!rowClearance(r)) add('1')
      } else if (f === 'graduate') {
        if (r.facts?.graduate) add('1')
      } else if (f === 'skill') {
        for (const s of rowSkills(r, q.skill_strength)) add(s)
      } else if (f === 'hire') {
        add(r.intermediary ? 'intermediary' : 'direct')
      } else {
        for (const v of LEVELS) if (passesLevel(r, v)) add(v)
      }
    }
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
