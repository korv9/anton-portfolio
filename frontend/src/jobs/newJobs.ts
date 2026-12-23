/**
 * The New jobs feed: which open ads are new, on which Swedish day, and since when. Pure, for the
 * unit tests. The rules are written out in docs/products/jobs/job-assistant.md.
 *
 * - An ad is dated by the publication its source states, never by when it was changed.
 * - An ad held here before its stated publication was published again: it keeps the earlier day.
 * - An ad without a stated publication is dated by when it was found, and kept apart, so a newly
 *   connected source cannot fill the feed with old ads.
 */
import type { Ad, ExpTone, Row } from './model.ts'
import { expTone } from './model.ts'
import { stockholmDay } from './newMatches.ts'
import { parseTimestamp } from './query.ts'

export type Dated = {
  row: Row
  /** YYYY-MM-DD in Sweden. */
  day: string
  /** HH:MM in Sweden, only when the source states a time. */
  time: string
  kind: 'published' | 'republished' | 'found'
}

const CLOCK = new Intl.DateTimeFormat('sv-SE', {
  timeZone: 'Europe/Stockholm',
  hour: '2-digit',
  minute: '2-digit',
})
const LOCAL = /^\d{4}-\d{2}-\d{2}T\d{2}:\d{2}[\d:.]*$/

/** Source times without an offset are Swedish already, which saves a slow conversion per ad. */
const dayOf = (iso: string | null | undefined) =>
  iso && LOCAL.test(iso) ? iso.slice(0, 10) : stockholmDay(iso)

function timeOf(iso: string | null | undefined) {
  if (!iso || iso.length < 16 || iso.includes('T00:00')) return ''
  if (LOCAL.test(iso)) return iso.slice(11, 16)
  const ms = parseTimestamp(iso)
  return Number.isNaN(ms) ? '' : CLOCK.format(ms)
}

function date(row: Row): Dated | null {
  const { published, first_seen } = row.ad
  const day = dayOf(published)
  if (!day) {
    const found = dayOf(first_seen)
    return found ? { row, day: found, time: '', kind: 'found' } : null
  }
  // The Swedish day is never before the UTC day, so most ads need no conversion here.
  if (first_seen && first_seen.slice(0, 10) < day) {
    const seen = dayOf(first_seen)
    if (seen && seen < day)
      return { row, day: seen, time: '', kind: 'republished' }
  }
  // Merged ads keep the earliest date, which may lack the time another source states.
  const time =
    timeOf(published) ||
    timeOf(row.sources?.find((s) => dayOf(s.published) === day)?.published)
  return { row, day, time, kind: 'published' }
}

const known = new WeakMap<Row, Dated | null>()
export function dated(row: Row): Dated | null {
  let answer = known.get(row)
  if (answer === undefined) known.set(row, (answer = date(row)))
  return answer
}

export const addDays = (day: string, n: number) =>
  new Date(Date.parse(day + 'T00:00:00Z') + n * 86_400_000)
    .toISOString()
    .slice(0, 10)

/** What the previous visit had already been given. */
export type Cutoff = {
  /** When the data of that visit was built. */
  at: string
  /** The reader said they had seen it all, so ads found on that same day are not repeated. */
  reviewed?: boolean
}
export const SINCE = ['visit', '1', '7', '30'] as const
export type Since = (typeof SINCE)[number]

/** How late a source may be: an ad published this long before the last visit can still be new to it. */
const LATE_DAYS = 7

/** Whether the ad came into the data after the cutoff. Some sources state only the day. */
function foundSince(ad: Ad, cutoff: Cutoff) {
  if (!ad.first_seen) return false
  if (ad.first_seen.length > 10)
    return parseTimestamp(ad.first_seen) > Date.parse(cutoff.at)
  const last = stockholmDay(cutoff.at)!
  return cutoff.reviewed ? ad.first_seen > last : ad.first_seen >= last
}

/** The test for one period; what it compares with is worked out once. */
function newSince(since: Since, now: Date, cutoff: Cutoff | null) {
  const today = stockholmDay(now.toISOString())!
  if (since === 'visit') {
    if (!cutoff) return () => false
    const last = stockholmDay(cutoff.at)!
    const from = addDays(last, -LATE_DAYS)
    return (d: Dated) =>
      d.day <= today &&
      (d.row.ad.first_seen
        ? d.day >= from && foundSince(d.row.ad, cutoff)
        : d.day > last)
  }
  if (since === '1') {
    const yesterday = addDays(today, -1)
    // Without a time the ad may be from any hour of its day, so yesterday's are kept.
    return (d: Dated) =>
      d.day <= today &&
      d.day >= yesterday &&
      (!d.time ||
        now.getTime() - parseTimestamp(`${d.day}T${d.time}:00`) <= 86_400_000)
  }
  const before = addDays(today, -Number(since))
  return (d: Dated) => d.day <= today && d.day > before
}

export type FeedDay = {
  day: string
  rows: Dated[]
  tones: Record<ExpTone, number>
}
export type Feed = {
  days: FeedDay[]
  /** Ads no source gives a publication date, newest found first. */
  undated: Dated[]
  total: number
}

/** The new ads per day, newest first. `rows` are open, unique vacancies (openUniqueVacancies). */
export function newJobs(
  rows: Row[],
  since: Since,
  now: Date,
  cutoff: Cutoff | null,
): Feed {
  const isNew = newSince(since, now, cutoff)
  const fresh = rows
    .map(dated)
    .filter((d): d is Dated => d !== null && isNew(d))
  const key = (d: Dated) => `${d.day} ${d.time}`
  fresh.sort((a, b) => {
    const [x, y] = [key(a), key(b)]
    return x < y ? 1 : x > y ? -1 : a.row.ad.id < b.row.ad.id ? 1 : -1
  })
  const days: FeedDay[] = []
  const undated: Dated[] = []
  for (const d of fresh) {
    if (d.kind === 'found') {
      undated.push(d)
      continue
    }
    let last = days.at(-1)
    if (last?.day !== d.day) {
      last = {
        day: d.day,
        rows: [],
        tones: { junior: 0, mid: 0, senior: 0, student: 0, none: 0 },
      }
      days.push(last)
    }
    last.rows.push(d)
    last.tones[expTone(d.row.facts)]++
  }
  return { days, undated, total: fresh.length }
}

export type Visit = {
  /** What the previous visit had; none on the first visit. */
  cutoff: Cutoff | null
  /** The data this visit has. */
  latest: string
  /** When this visit was last active. */
  active: number
}

/** Away for this long and the next load is a new visit; reloads and new tabs before that are not. */
export const VISIT_ENDS = 4 * 3_600_000

const validTime = (iso: unknown, now: number): iso is string =>
  typeof iso === 'string' && Date.parse(iso) <= now + 3_600_000

/** The visit after `built` (when the loaded data was built) has arrived. Bad or future values are dropped. */
export function nextVisit(raw: string | null, built: string, now: number) {
  let last: Partial<Visit> | null = null
  try {
    last = JSON.parse(raw ?? 'null')
  } catch {
    /* A damaged value counts as no earlier visit. */
  }
  const cutoff = validTime(last?.cutoff?.at, now)
    ? { at: last!.cutoff!.at, reviewed: last!.cutoff!.reviewed === true }
    : null
  const visit: Visit = { cutoff, latest: built, active: now }
  if (!last || !validTime(last.latest, now)) return visit
  const active = Number(last.active)
  if (!(active <= now) || now - active > VISIT_ENDS)
    visit.cutoff = {
      at: last.latest,
      // What was marked as seen stays seen when no newer data has been read since.
      reviewed: cutoff?.at === last.latest && cutoff.reviewed,
    }
  return visit
}
