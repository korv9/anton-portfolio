/**
 * The job assistant's data (docs/products/jobs/job-assistant.md): the released files job-assistant/*.json,
 * read through the delivery manifest, and the owner's records at /api/jobs/*, read and written
 * only with the owner token, kept on this device until the owner forgets it.
 */
import { fetchJson } from '../dataSource'
import type { CvProfile, StoredCv } from './cvParser'
import type { Delivered, Optional, Records } from './model'
import { normalizePreferences, type UserPreferences } from './preferences'
import type { MarketFiles } from './market-figures'

export * from './model'

// What the page uses when an optional file fails: no technologies or facts, no ads from other boards.
const EMPTY: Record<Optional, unknown> = {
  features: { features: [], ads: {} },
  links: { ads: [] },
}

/**
 * ads.json is required; a failed features or links file is noted and left empty. status.json
 * falls back to the same fields in ads.json, where releases before it kept them.
 */
export async function loadDelivered(): Promise<Delivered> {
  const optional = Object.keys(EMPTY) as Optional[]
  const [ads, status, ...rest] = await Promise.allSettled(
    ['ads', 'status', ...optional].map((n) =>
      fetchJson<unknown>(`job-assistant/${n}.json`),
    ),
  )
  if (ads.status === 'rejected') throw ads.reason
  const missing = optional.filter((_, i) => rest[i].status === 'rejected')
  const [features, links] = rest.map((r, i) =>
    r.status === 'fulfilled' ? r.value : EMPTY[optional[i]],
  )
  const legacy = ads.value as Delivered['ads']
  const current =
    status.status === 'fulfilled'
      ? status.value
      : {
          fetched_until: legacy.fetched_until ?? null,
          pipeline: legacy.pipeline,
          runs: legacy.runs ?? [],
        }
  return {
    ads: ads.value,
    status: current,
    features,
    links,
    missing,
  } as Delivered
}

const problem = (status: number): Records['problem'] =>
  status === 401 ? 'token' : status === 503 ? 'storage' : 'offline'

function authHeaders(extra: Record<string, string> = {}): HeadersInit {
  const token = ownerToken()
  return token ? { ...extra, Authorization: `Bearer ${token}` } : extra
}

/**
 * The user's statuses from D1 (/api/jobs/reviews), read via Google session cookie or legacy
 * owner token. Empty and marked unavailable when signed out or unreachable.
 */
export async function loadRecords(signedIn = false): Promise<Records> {
  const token = ownerToken()
  const none = { reviews: {}, available: false }
  if (!signedIn && !token) return none
  try {
    const r = await fetch('/api/jobs/reviews', {
      credentials: 'same-origin',
      headers: authHeaders(),
    })
    if (!r.ok) return { ...none, problem: problem(r.status) }
    return { ...(await r.json()), available: true }
  } catch {
    return { ...none, problem: 'offline' }
  }
}

/** Loads saved account preferences from /api/jobs/preferences when signed in. */
export async function loadPreferences(signedIn = false): Promise<{
  preferences: UserPreferences | null
  available: boolean
}> {
  const token = ownerToken()
  if (!signedIn && !token) return { preferences: null, available: false }
  try {
    const r = await fetch('/api/jobs/preferences', {
      credentials: 'same-origin',
      headers: authHeaders(),
    })
    if (!r.ok) return { preferences: null, available: false }
    const body = (await r.json()) as {
      preferences?: Partial<UserPreferences> | null
    }
    return {
      preferences: body.preferences
        ? normalizePreferences(body.preferences)
        : null,
      available: true,
    }
  } catch {
    return { preferences: null, available: false }
  }
}

/** Saves account preferences to /api/jobs/preferences when signed in. */
export async function savePreferences(prefs: UserPreferences) {
  await write('preferences', 'PUT', JSON.stringify(normalizePreferences(prefs)))
}

/** Batch-syncs local localStorage marks to D1 (latest updated_at wins). */
export async function syncReviews(
  items: {
    job_id: string
    status: string
    note?: string
    updated_at?: string
  }[],
): Promise<{
  synced: number
  reviews: Records['reviews']
}> {
  return write('reviews/sync', 'POST', JSON.stringify({ reviews: items }))
}

/** Removes a saved review mark/note from D1. */
export async function deleteReview(id: string) {
  const response = await fetch(`/api/jobs/reviews/${encodeURIComponent(id)}`, {
    method: 'DELETE',
    credentials: 'same-origin',
    headers: authHeaders(),
  })
  const result = await response.json().catch(() => ({}))
  if (!response.ok) throw new Error(result.error ?? `HTTP ${response.status}`)
  return result
}

/** Loads the signed-in user's structured CV profile from /api/jobs/cv. */
export async function loadCv(signedIn: boolean): Promise<StoredCv | null> {
  if (!signedIn) return null
  try {
    const r = await fetch('/api/jobs/cv', {
      credentials: 'same-origin',
      cache: 'no-store',
    })
    if (!r.ok) return null
    const body = (await r.json()) as { cv?: StoredCv | null }
    return body.cv ?? null
  } catch {
    return null
  }
}

/** Saves the signed-in user's structured CV profile (and optional raw text) to /api/jobs/cv. */
export async function saveCv(payload: {
  filename: string | null
  profile: CvProfile
  store_text: boolean
  extracted_text?: string
}): Promise<{ updated_at: string; has_text: boolean }> {
  return write('cv', 'PUT', JSON.stringify(payload))
}

/** Deletes the signed-in user's CV row from D1. */
export async function deleteCv() {
  const response = await fetch('/api/jobs/cv', {
    method: 'DELETE',
    credentials: 'same-origin',
  })
  const result = await response.json().catch(() => ({}))
  if (!response.ok) throw new Error(result.error ?? `HTTP ${response.status}`)
  return result
}

// localStorage: the owner pastes the token once per device (docs/products/jobs/job-assistant.md, Security of
// writes); it is sent only to this site's /api/jobs/ routes and removed by "Forget the token".
const TOKEN_KEY = 'job-assistant-owner-token'
export const ownerToken = () => {
  try {
    return localStorage.getItem(TOKEN_KEY) ?? ''
  } catch {
    return ''
  }
}

/** A write to the account routes; authenticates via session cookie or legacy owner token. */
export async function write(
  path: string,
  method: 'PUT' | 'POST',
  body: BodyInit,
  type = 'application/json',
) {
  const response = await fetch(`/api/jobs/${path}`, {
    method,
    body,
    credentials: 'same-origin',
    headers: authHeaders({ 'Content-Type': type }),
  })
  const result = await response.json().catch(() => ({}))
  if (!response.ok) throw new Error(result.error ?? `HTTP ${response.status}`)
  return result
}

const MARKET: Record<keyof MarketFiles, string> = {
  weekly: 'jobs/market-weekly.json',
  market: 'jobs/market.json',
  week: 'jobs/ads-week.json',
  month: 'jobs/ads-month.json',
  year: 'jobs/ads-year.json',
  skills: 'jobs/skill-trends.json',
  terms: 'jobs/rising-terms.json',
  employers: 'jobs/employer-top.json',
  closing: 'job-assistant/time-to-close.json',
}
let market: Promise<{
  files: MarketFiles
  missing: (keyof MarketFiles)[]
}> | null = null
/**
 * The market tab's files, fetched once, when the tab first opens. A file that fails is left out
 * and named in `missing`, so its cards are not drawn.
 */
export function loadMarket() {
  const keys = Object.keys(MARKET) as (keyof MarketFiles)[]
  market ??= Promise.allSettled(keys.map((k) => fetchJson(MARKET[k]))).then(
    (results) => ({
      files: Object.fromEntries(
        keys.flatMap((k, i) => {
          const r = results[i]
          return r.status === 'fulfilled' ? [[k, r.value]] : []
        }),
      ) as MarketFiles,
      missing: keys.filter((_, i) => results[i].status === 'rejected'),
    }),
  )
  return market
}

type Texts = Record<string, { description: string; contact_redactions: number }>
let remaining: Promise<Texts> | null = null
/**
 * The full text of an ad, from texts-remaining.json (about 8 MB): fetched once, only when an ad
 * is opened. A failure is not cached, so the next ad tries again.
 */
export function remainingText(id: string): Promise<string | undefined> {
  remaining ??= fetchJson<{ texts: Texts }>(
    'job-assistant/texts-remaining.json',
  ).then(
    (f) => f.texts,
    (e) => {
      remaining = null
      throw e
    },
  )
  return remaining.then((t) => t[id]?.description)
}
