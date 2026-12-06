/**
 * Pure matching, 3-tier cross-source deduplication, and Europe/Stockholm calendar-window logic
 * for "New jobs matching your stack" on Overview and its linked full-results view.
 *
 * Evidence hierarchy for deduplication:
 *   1. Shared ATS requisition ID scoped to the employer (Teamtailor, Greenhouse, Lever, Ashby,
 *      SmartRecruiters, Recruitee, Workable, Personio).
 *   2. Verified common job-posting application URL (generic careers homepages excluded).
 *   3. Conservative employer identity + normalized title + compatible location + <= 45d pub gap
 *      (preserves separate requisitions, multi-location openings, and ambiguous staffing ads).
 */
import { l } from '../i18n.ts'
import { CLASSES, type Row, type VacancySource } from './model.ts'
import type { MatchWindow } from './preferences.ts'
import { stackFit, type StackFit } from './stack.ts'

const STOCKHOLM_DAY_FMT = new Intl.DateTimeFormat('sv-SE', {
  timeZone: 'Europe/Stockholm',
  year: 'numeric',
  month: '2-digit',
  day: '2-digit',
})

const STOCKHOLM_WALL_FMT = new Intl.DateTimeFormat('en-CA', {
  timeZone: 'Europe/Stockholm',
  year: 'numeric',
  month: '2-digit',
  day: '2-digit',
  hour: '2-digit',
  minute: '2-digit',
  second: '2-digit',
  hour12: false,
})

const TRACKING_PARAMS = new Set([
  'utm_source',
  'utm_medium',
  'utm_campaign',
  'utm_term',
  'utm_content',
  'gh_src',
  'gh_jid',
  'ref',
  'source',
  'src',
  'trk',
  'fbclid',
  'gclid',
])

const GENERIC_PATHS = new Set([
  '',
  '/',
  '/jobs',
  '/careers',
  '/career',
  '/karriar',
  '/lediga-jobb',
  '/lediga-tjanster',
  '/open-positions',
  '/positions',
  '/vacancies',
])

const ATS_REQ_PATTERNS: [string, RegExp][] = [
  ['teamtailor', /https?:\/\/([\w-]+)\.teamtailor\.com\/jobs\/(\d+)/i],
  [
    'greenhouse',
    /https?:\/\/(?:boards|job-boards)(?:\.eu)?\.greenhouse\.io\/([\w-]+)\/jobs\/(\d+)/i,
  ],
  ['lever', /https?:\/\/jobs(?:\.eu)?\.lever\.co\/([\w-]+)\/([0-9a-f-]{8,})/i],
  ['ashby', /https?:\/\/jobs\.ashbyhq\.com\/([\w.-]+)\/([0-9a-f-]{8,})/i],
  [
    'smartrecruiters',
    /https?:\/\/(?:jobs|careers)\.smartrecruiters\.com\/([\w-]+)\/(\d+)/i,
  ],
  ['recruitee', /https?:\/\/([\w-]+)\.recruitee\.com\/o\/([\w-]+)/i],
  ['workable', /https?:\/\/apply\.workable\.com\/([\w-]+)\/j\/([A-Z0-9]+)/i],
  ['personio', /https?:\/\/([\w-]+)\.jobs\.personio\.(?:de|com)\/job\/(\d+)/i],
  [
    'varbi',
    /https?:\/\/([\w-]+)\.varbi\.com\/(?:se|en)\/what:job\/jobID:(\d+)/i,
  ],
  ['teamtailor_custom', /https?:\/\/([\w.-]+)\/jobs\/(\d+)-[\w-]+/i],
]

function stockholmWallMs(ms: number): number {
  const parts = STOCKHOLM_WALL_FMT.formatToParts(new Date(ms))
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

/** Parses an ISO timestamp, treating offset-free JobTech timestamps as Europe/Stockholm local time. */
export function parsePublishedMs(iso: string | null | undefined): number {
  const s = (iso ?? '').trim()
  if (!s) return NaN
  if (/(?:Z|[+-]\d{2}:?\d{2})$/i.test(s) || !s.includes('T'))
    return Date.parse(s)
  const guess = Date.parse(s + 'Z')
  if (Number.isNaN(guess)) return NaN
  const first = guess - (stockholmWallMs(guess) - guess)
  return first - (stockholmWallMs(first) - guess)
}

/** Returns YYYY-MM-DD in Europe/Stockholm for any ISO timestamp, or null when missing/invalid. */
export function stockholmDay(iso: string | null | undefined): string | null {
  const s = (iso ?? '').trim()
  if (!s) return null
  if (/^\d{4}-\d{2}-\d{2}$/.test(s)) return s
  const ms = parsePublishedMs(s)
  if (Number.isNaN(ms)) return null
  return STOCKHOLM_DAY_FMT.format(new Date(ms))
}

function calendarDaysBetween(fromDay: string, toDay: string): number | null {
  const a = Date.parse(fromDay + 'T00:00:00Z')
  const b = Date.parse(toDay + 'T00:00:00Z')
  if (Number.isNaN(a) || Number.isNaN(b)) return null
  return Math.round((b - a) / 86_400_000)
}

/**
 * True when `published` falls within the last `windowDays` Europe/Stockholm calendar days
 * ending on `todayStockholm`. Unknown publication dates return false.
 */
export function inPublishedWindow(
  published: string | null | undefined,
  windowDays: MatchWindow | string,
  todayStockholm: string,
): boolean {
  const pubDay = stockholmDay(published)
  if (!pubDay) return false
  const diff = calendarDaysBetween(pubDay, todayStockholm)
  const days = Number(windowDays)
  if (diff == null || !days) return false
  return diff >= 0 && diff < days
}

export function extractAtsRequisition(
  url: string | null | undefined,
): string | null {
  if (!url) return null
  for (const [platform, pat] of ATS_REQ_PATTERNS) {
    const m = pat.exec(url)
    if (m) return `${platform}:${m[1].toLowerCase()}:${m[2].toLowerCase()}`
  }
  return null
}

export function canonicalJobUrl(url: string | null | undefined): string | null {
  if (!url || !url.startsWith('https://')) return null
  try {
    const parsed = new URL(url)
    const path = parsed.pathname.replace(/\/+$/, '') || '/'
    if (GENERIC_PATHS.has(path.toLowerCase())) return null
    const params = [...parsed.searchParams.entries()]
      .filter(([k]) => !TRACKING_PARAMS.has(k.toLowerCase()))
      .sort(([a], [b]) => a.localeCompare(b))
    const qs = params.length
      ? '?' + params.map(([k, v]) => `${k}=${v}`).join('&')
      : ''
    return `https://${parsed.hostname.toLowerCase()}${path}${qs}`
  } catch {
    return null
  }
}

const normText = (s: string | null | undefined) =>
  (s ?? '').trim().toLocaleLowerCase('sv').replace(/\s+/g, ' ')

const foldEmployer = (s: string | null | undefined) =>
  (s ?? '')
    .toLocaleLowerCase('sv')
    .replace(/\b(ab|publ|aktiebolag|sverige|sweden|group|holding)\b/g, ' ')
    .replace(/[^a-z0-9åäö]+/g, '')

function locationCompatible(a: Row, b: Row): boolean {
  const ma = normText(a.ad.municipality)
  const mb = normText(b.ad.municipality)
  if (ma && mb) return ma === mb
  const ra = normText(a.ad.region)
  const rb = normText(b.ad.region)
  if (ra && rb) return ra === rb
  return !ma && !mb
}

function earliestIso(
  a: string | null | undefined,
  b: string | null | undefined,
): string | null {
  const ta = parsePublishedMs(a)
  const tb = parsePublishedMs(b)
  if (!Number.isNaN(ta) && !Number.isNaN(tb)) return ta <= tb ? a! : b!
  if (!Number.isNaN(ta)) return a!
  if (!Number.isNaN(tb)) return b!
  return a ?? b ?? null
}

function defaultSource(r: Row): VacancySource {
  const kind = r.source_kind ?? (r.external ? 'job_links' : 'platsbanken')
  const label =
    kind === 'platsbanken'
      ? 'Platsbanken'
      : r.external?.[0]?.site ||
        (kind === 'ats' ? 'Career site' : 'JobAd Links')
  return {
    source: kind,
    label,
    source_id: r.ad.id,
    url: r.ad.application_url ?? r.ad.source_url,
    employer: r.ad.employer,
    published: r.ad.published,
    first_seen: r.ad.first_seen,
    match_evidence: 'canonical',
  }
}

/**
 * Keeps only currently open vacancies and resolves cross-source duplicates using our 3-tier
 * evidence hierarchy, preserving contributing sources, earliest publication date, direct ATS
 * application URL, and any saved/applied mark across merged IDs.
 */
export function openUniqueVacancies(rows: Row[]): Row[] {
  const open = rows.filter(
    (r) =>
      !r.ad.removed_at &&
      !r.ad.expired &&
      !r.ad.duplicate_of &&
      r.mine !== 'closed',
  )
  const out: Row[] = []
  const reqSets: Set<string>[] = []
  const byReq = new Map<string, number>()
  const byUrl = new Map<string, number>()
  const byKey = new Map<string, number[]>()

  for (const r of open) {
    const urls = [
      r.ad.application_url,
      r.ad.source_url,
      ...(r.external?.map((x) => x.url) ?? []),
    ].filter((u): u is string => Boolean(u))
    const req = urls.map(extractAtsRequisition).find(Boolean) ?? null
    const normUrls = urls
      .map(canonicalJobUrl)
      .filter((u): u is string => Boolean(u))
    const empKeys = [
      ...(r.ad.organisation_number ? [`org:${r.ad.organisation_number}`] : []),
      ...(foldEmployer(r.ad.employer)
        ? [`name:${foldEmployer(r.ad.employer)}`]
        : []),
    ]
    const titleKey = normText(r.ad.headline)
    const compositeKeys = titleKey
      ? empKeys.map((ek) => `${ek}|${titleKey}`)
      : []

    let matchIdx: number | undefined
    let evidence: VacancySource['match_evidence'] = 'canonical'

    if (req && byReq.has(req)) {
      matchIdx = byReq.get(req)
      evidence = 'ats_requisition_id'
    }
    if (matchIdx === undefined) {
      for (const cu of normUrls) {
        if (byUrl.has(cu)) {
          matchIdx = byUrl.get(cu)
          evidence = 'application_url'
          break
        }
      }
    }
    if (matchIdx === undefined && compositeKeys.length) {
      const candidates = new Set<number>()
      for (const ck of compositeKeys) {
        for (const idx of byKey.get(ck) ?? []) candidates.add(idx)
      }
      for (const idx of candidates) {
        const cand = out[idx]
        // Never merge two vacancies that both carry distinct employer-scoped requisition IDs
        if (req && reqSets[idx].size > 0 && !reqSets[idx].has(req)) continue
        if (!locationCompatible(cand, r)) continue
        const dA = stockholmDay(cand.ad.published)
        const dB = stockholmDay(r.ad.published)
        if (dA && dB) {
          const gap = Math.abs(calendarDaysBetween(dA, dB) ?? 0)
          if (gap > 45) continue
        }
        // Conservative: do not merge ambiguous intermediary ads without org number or strong URL/req
        if ((cand.intermediary || r.intermediary) && !r.ad.organisation_number)
          continue
        matchIdx = idx
        evidence = 'employer_title_location'
        break
      }
    }

    const rSources = (r.sources?.length ? r.sources : [defaultSource(r)]).map(
      (s) => (matchIdx !== undefined ? { ...s, match_evidence: evidence } : s),
    )

    if (matchIdx === undefined) {
      const idx = out.length
      out.push({
        ...r,
        sources: rSources,
        merged_ids: r.merged_ids ?? [r.ad.id],
      })
      reqSets.push(req ? new Set([req]) : new Set())
      if (req) byReq.set(req, idx)
      for (const cu of normUrls) byUrl.set(cu, idx)
      for (const ck of compositeKeys) {
        const list = byKey.get(ck)
        if (list) list.push(idx)
        else byKey.set(ck, [idx])
      }
    } else {
      const existing = out[matchIdx]
      // Prefer Platsbanken as primary canonical record so full text & stable IDs stay intact.
      const preferNew = Boolean(existing.external) && !r.external
      const primary = preferNew ? r : existing
      const secondary = preferNew ? existing : r
      const earliestPub = earliestIso(
        primary.ad.published,
        secondary.ad.published,
      )
      const earliestSeen =
        earliestIso(primary.ad.first_seen, secondary.ad.first_seen) ??
        primary.ad.first_seen
      const primaryApply = primary.ad.application_url ?? primary.ad.source_url
      const secApply = secondary.ad.application_url ?? secondary.ad.source_url
      const bestApply =
        extractAtsRequisition(secApply) && !extractAtsRequisition(primaryApply)
          ? secApply
          : (primary.ad.application_url ?? secondary.ad.application_url)
      const mergedFeatures =
        primary.features || secondary.features
          ? [
              ...new Set([
                ...(primary.features ?? []),
                ...(secondary.features ?? []),
              ]),
            ]
          : undefined
      const combinedSources = [
        ...(existing.sources ?? [defaultSource(existing)]),
        ...rSources,
      ]
      const combinedIds = [
        ...new Set([
          ...(existing.merged_ids ?? [existing.ad.id]),
          ...(r.merged_ids ?? [r.ad.id]),
        ]),
      ]
      out[matchIdx] = {
        ...primary,
        ad: {
          ...primary.ad,
          published: earliestPub,
          first_seen: earliestSeen,
          application_url: bestApply,
          municipality: primary.ad.municipality ?? secondary.ad.municipality,
          region: primary.ad.region ?? secondary.ad.region,
        },
        mine: primary.mine ?? secondary.mine,
        features: mergedFeatures,
        sources: combinedSources,
        merged_ids: combinedIds,
      }
      if (req) {
        reqSets[matchIdx].add(req)
        if (!byReq.has(req)) byReq.set(req, matchIdx)
      }
      for (const cu of normUrls) if (!byUrl.has(cu)) byUrl.set(cu, matchIdx)
    }
  }

  return out
}

/** Stack-match eligibility: at least one selected technology is named by the vacancy. */
export function isStackMatch(row: Row, stack: string[]): StackFit | null {
  if (!stack.length) return null
  const fit = stackFit(row, stack)
  if (!fit || fit.have.length === 0 || fit.class === 'outside') return null
  return fit
}

/** Comparator: strongest match first, newest publication date first for ties, then ad ID. */
export function compareMatches(stack: string[]) {
  return (a: Row, b: Row): number => {
    const fa = stackFit(a, stack)
    const fb = stackFit(b, stack)
    const ca = fa ? CLASSES.indexOf(fa.class) : 99
    const cb = fb ? CLASSES.indexOf(fb.class) : 99
    if (ca !== cb) return ca - cb
    const sa = fa?.score ?? fa?.have.length ?? 0
    const sb = fb?.score ?? fb?.have.length ?? 0
    if (sa !== sb) return sb - sa
    const ha = fa?.have.length ?? 0
    const hb = fb?.have.length ?? 0
    if (ha !== hb) return hb - ha
    const ta = parsePublishedMs(a.ad.published)
    const tb = parsePublishedMs(b.ad.published)
    const pa = Number.isNaN(ta) ? -Infinity : ta
    const pb = Number.isNaN(tb) ? -Infinity : tb
    if (pa !== pb) return pb - pa
    return a.ad.id.localeCompare(b.ad.id)
  }
}

/** Human-readable match explanation, e.g. "SQL required · Python preferred". */
export function matchReason(row: Row, stack: string[]): string {
  const fit = isStackMatch(row, stack)
  if (!fit) return ''
  const reqSet = new Set(row.required ?? row.facts?.required ?? [])
  const prefSet = new Set(row.preferred ?? row.facts?.preferred ?? [])
  const parts: string[] = []
  const req = fit.have.filter((s) => reqSet.has(s))
  const pref = fit.have.filter((s) => !reqSet.has(s) && prefSet.has(s))
  const other = fit.have.filter((s) => !reqSet.has(s) && !prefSet.has(s))
  for (const s of req.slice(0, 3)) parts.push(`${s} ${l('required', 'krav')}`)
  for (const s of pref.slice(0, 3))
    parts.push(`${s} ${l('preferred', 'meriterande')}`)
  if (!parts.length && other.length) {
    return `${l('Matches', 'Matchar')} ${other.slice(0, 4).join(', ')}`
  }
  if (other.length && parts.length < 3) {
    parts.push(...other.slice(0, 3 - parts.length))
  }
  return parts.join(' · ')
}

/** Concise source attribution label for cards, e.g. "Platsbanken · Teamtailor" or "Teamtailor". */
export function sourceSummary(row: Row): string {
  const labels = [
    ...new Set((row.sources ?? [defaultSource(row)]).map((s) => s.label)),
  ]
  return labels.join(' · ')
}
