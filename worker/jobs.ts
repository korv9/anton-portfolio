/**
 * The job assistant's owner records in D1 (docs/products/jobs/job-assistant.md). Both reads and
 * writes need the Worker secret JOB_ASSIST_TOKEN as a bearer token, compared in constant time, and
 * writes come from the site's own origin or from no browser at all.
 *
 * One table, records(kind, key, value, updated_at), holds the active kinds:
 *   review       key = ad id; {status, note}
 *   preferences  key = 'default'; {stack, place, level, role, work, graduate, no_clearance, window}
 */

import { resolveActor, type AuthEnv } from './auth.ts'

export type D1 = {
  prepare: (sql: string) => {
    bind: (...values: unknown[]) => {
      run: () => Promise<{ meta?: { changes?: number } }>
      all: <T>() => Promise<{ results: T[] }>
      first: <T>() => Promise<T | null>
    }
  }
}
export type JobsEnv = { JOBS_DB?: D1; JOB_ASSIST_TOKEN?: string }
type Row = { key: string; value: string; updated_at: string }
type UserReviewRow = {
  job_id: string
  status: string
  note: string
  updated_at: string
}
type UserPrefsRow = { preferences_json: string; updated_at: string }
type UserCvRow = {
  filename: string | null
  profile_json: string
  extracted_text: string | null
  updated_at: string
}

export const STATUSES = [
  'new',
  'review',
  'interesting',
  'pass',
  'applied',
  'interview',
  'offer',
  'rejected',
  'closed',
]
const AD_ID = /^[0-9A-Za-z_-]{1,80}$/

export const SQL = {
  upsert:
    'insert into records (kind, key, value, updated_at) values (?, ?, ?, ?) ' +
    'on conflict (kind, key) do update set value = excluded.value, updated_at = excluded.updated_at',
  get: 'select key, value, updated_at from records where kind = ? and key = ?',
  list: 'select key, value, updated_at from records where kind = ? order by key',
  delete: 'delete from records where kind = ? and key = ?',
}

export const USER_SQL = {
  upsertReview:
    'insert into user_job_reviews (user_id, job_id, status, note, updated_at) values (?, ?, ?, ?, ?) ' +
    'on conflict (user_id, job_id) do update set status = excluded.status, note = excluded.note, updated_at = excluded.updated_at',
  syncReview:
    'insert into user_job_reviews (user_id, job_id, status, note, updated_at) values (?, ?, ?, ?, ?) ' +
    'on conflict (user_id, job_id) do update set status = excluded.status, note = excluded.note, updated_at = excluded.updated_at ' +
    'where excluded.updated_at > user_job_reviews.updated_at',
  deleteReview: 'delete from user_job_reviews where user_id = ? and job_id = ?',
  getReview:
    'select job_id, status, note, updated_at from user_job_reviews where user_id = ? and job_id = ?',
  listReviews:
    'select job_id, status, note, updated_at from user_job_reviews where user_id = ? order by job_id',
  upsertPreferences:
    'insert into user_preferences (user_id, preferences_json, updated_at) values (?, ?, ?) ' +
    'on conflict (user_id) do update set preferences_json = excluded.preferences_json, updated_at = excluded.updated_at',
  getPreferences:
    'select preferences_json, updated_at from user_preferences where user_id = ?',
  upsertCv:
    'insert into user_cvs (user_id, filename, profile_json, extracted_text, updated_at) values (?, ?, ?, ?, ?) ' +
    'on conflict (user_id) do update set filename = excluded.filename, profile_json = excluded.profile_json, extracted_text = excluded.extracted_text, updated_at = excluded.updated_at',
  getCv:
    'select filename, profile_json, extracted_text, updated_at from user_cvs where user_id = ?',
  deleteCv: 'delete from user_cvs where user_id = ?',
}
const MAX_SYNC_ITEMS = 200
const EXP_LEVELS = ['', 'junior', 'mid', 'senior'] as const
const WORK_MODES = ['', 'remote', 'hybrid', 'onsite'] as const

export const reply = (body: unknown, status = 200) =>
  Response.json(body, {
    status,
    headers: {
      'Cache-Control': 'no-store',
      'X-Content-Type-Options': 'nosniff',
      'Referrer-Policy': 'strict-origin-when-cross-origin',
    },
  })

async function same(a: string, b: string) {
  const enc = new TextEncoder()
  const [x, y] = await Promise.all(
    [a, b].map((s) => crypto.subtle.digest('SHA-256', enc.encode(s))),
  )
  const subtle = crypto.subtle as SubtleCrypto & {
    timingSafeEqual?: (a: ArrayBuffer, b: ArrayBuffer) => boolean
  }
  if (subtle.timingSafeEqual) return subtle.timingSafeEqual(x, y)
  const u = new Uint8Array(x)
  const v = new Uint8Array(y)
  return u.reduce((d, n, i) => d | (n ^ v[i]), 0) === 0
}

/** Whether a write or owner read may go ahead: right token, and no foreign browser origin. */
export async function owner(request: Request, env: JobsEnv) {
  const origin = request.headers.get('Origin')
  if (origin && origin !== new URL(request.url).origin) return false
  const token = (request.headers.get('Authorization') ?? '').replace(
    /^Bearer\s+/i,
    '',
  )
  return Boolean(
    env.JOB_ASSIST_TOKEN && token && (await same(token, env.JOB_ASSIST_TOKEN)),
  )
}

const parse = (row: Row | null) =>
  row && { ...JSON.parse(row.value), updated_at: row.updated_at }

async function put(db: D1, kind: string, key: string, value: unknown) {
  const at = new Date().toISOString()
  await db.prepare(SQL.upsert).bind(kind, key, JSON.stringify(value), at).run()
  return at
}

async function list(db: D1, kind: string) {
  const { results } = await db.prepare(SQL.list).bind(kind).all<Row>()
  return results
}

/**
 * The body's bytes, or null above max bytes: a declared length is refused before it is read, and
 * a chunked body without one stops being read once it passes the limit.
 */
export async function readCapped(request: Request, max: number) {
  if (Number(request.headers.get('Content-Length') ?? 0) > max) return null
  const reader = request.body?.getReader()
  const chunks: Uint8Array[] = []
  let size = 0
  for (let r = await reader?.read(); r && !r.done; r = await reader!.read()) {
    size += r.value.length
    if (size > max) {
      await reader!.cancel()
      return null
    }
    chunks.push(r.value)
  }
  const bytes = new Uint8Array(size)
  chunks.reduce((at, c) => (bytes.set(c, at), at + c.length), 0)
  return bytes
}

export async function readJson(request: Request, max: number) {
  const bytes = await readCapped(request, max)
  if (!bytes) return null
  const raw = new TextDecoder().decode(bytes)
  try {
    const value = JSON.parse(raw)
    return value && typeof value === 'object' && !Array.isArray(value)
      ? value
      : null
  } catch {
    return null
  }
}

export async function hex(bytes: BufferSource) {
  const d = await crypto.subtle.digest('SHA-256', bytes)
  return [...new Uint8Array(d)]
    .map((b) => b.toString(16).padStart(2, '0'))
    .join('')
}

export async function jobs(request: Request, env: AuthEnv): Promise<Response> {
  const db = env.JOBS_DB
  if (!db)
    return reply({ error: 'job assistant storage is not configured' }, 503)
  const path = new URL(request.url).pathname
    .slice('/api/jobs/'.length)
    .split('/')
  const isReviews = path[0] === 'reviews' && path.length <= 2
  const isPrefs = path[0] === 'preferences' && path.length === 1
  const isCv = path[0] === 'cv' && path.length === 1
  if (!isReviews && !isPrefs && !isCv) return reply({ error: 'not found' }, 404)
  // Statuses, notes, preferences and CVs require either an authenticated session or owner token.
  const actor = await resolveActor(request, env)
  if (!actor) return reply({ error: 'owner token required' }, 401)
  const userId = actor.userId

  if (isCv) {
    // Multi-user CV storage requires an authenticated Google session (legacy owner-token /cv stays 404).
    if (actor.kind !== 'session') return reply({ error: 'not found' }, 404)
    if (request.method === 'GET') {
      const row = await db
        .prepare(USER_SQL.getCv)
        .bind(actor.userId)
        .first<UserCvRow>()
      if (!row) return reply({ cv: null })
      return reply({
        cv: {
          filename: row.filename,
          profile: JSON.parse(row.profile_json),
          has_text: Boolean(
            row.extracted_text && row.extracted_text.length > 0,
          ),
          updated_at: row.updated_at,
        },
      })
    }
    if (request.method === 'DELETE') {
      await db.prepare(USER_SQL.deleteCv).bind(actor.userId).run()
      return reply({ deleted: true })
    }
    if (request.method === 'PUT') {
      const b = await readJson(request, 32_768)
      if (!b || !b.profile || typeof b.profile !== 'object') {
        return reply({ error: 'invalid cv payload' }, 400)
      }
      const raw = b.profile as Record<string, unknown>
      const cleanList = (v: unknown, maxItems: number, maxLen: number) =>
        Array.isArray(v)
          ? [
              ...new Set(
                v
                  .filter(
                    (s): s is string =>
                      typeof s === 'string' &&
                      s.trim().length > 0 &&
                      s.trim().length <= maxLen,
                  )
                  .map((s) => s.trim()),
              ),
            ].slice(0, maxItems + 1)
          : null
      const skills = cleanList(raw.skills, 100, 80)
      const roles = cleanList(raw.roles ?? [], 10, 60)
      const preferredLocations = cleanList(
        raw.preferred_locations ?? [],
        20,
        80,
      )
      if (
        !skills ||
        skills.length > 100 ||
        !roles ||
        roles.length > 10 ||
        !preferredLocations ||
        preferredLocations.length > 20
      ) {
        return reply({ error: 'invalid cv profile fields' }, 400)
      }
      const experienceLevel =
        typeof raw.experience_level === 'string' &&
        (EXP_LEVELS as readonly string[]).includes(raw.experience_level)
          ? raw.experience_level
          : ''
      const workMode =
        typeof raw.work_mode === 'string' &&
        (WORK_MODES as readonly string[]).includes(raw.work_mode)
          ? raw.work_mode
          : ''
      const filename =
        typeof b.filename === 'string' && b.filename.trim().length <= 160
          ? b.filename.trim() || null
          : null
      const storeText = b.store_text === true
      const rawText =
        typeof b.extracted_text === 'string' ? b.extracted_text : ''
      if (storeText && rawText.length > 25_000) {
        return reply({ error: 'extracted_text up to 25,000 characters' }, 400)
      }
      const extractedText = storeText && rawText.trim() ? rawText : null
      const profile = {
        skills,
        roles,
        experience_level: experienceLevel,
        preferred_locations: preferredLocations,
        work_mode: workMode,
      }
      const at = new Date().toISOString()
      await db
        .prepare(USER_SQL.upsertCv)
        .bind(
          actor.userId,
          filename,
          JSON.stringify(profile),
          extractedText,
          at,
        )
        .run()
      return reply({ updated_at: at, has_text: Boolean(extractedText) })
    }
    return reply({ error: 'not found' }, 404)
  }

  if (isPrefs) {
    if (request.method === 'GET') {
      if (userId) {
        const row = await db
          .prepare(USER_SQL.getPreferences)
          .bind(userId)
          .first<UserPrefsRow>()
        return reply({
          preferences: row
            ? {
                ...JSON.parse(row.preferences_json),
                updated_at: row.updated_at,
              }
            : null,
        })
      }
      const row = await db
        .prepare(SQL.get)
        .bind('preferences', 'default')
        .first<Row>()
      return reply({ preferences: row ? parse(row) : null })
    }
    if (request.method === 'PUT') {
      const b = await readJson(request, 8_000)
      if (!b) return reply({ error: 'invalid preferences payload' }, 400)
      const stack = Array.isArray(b.stack)
        ? b.stack.filter(
            (s: unknown): s is string =>
              typeof s === 'string' && s.trim().length > 0 && s.length <= 80,
          )
        : null
      const str = (v: unknown, max = 100) =>
        typeof v === 'string' && v.length <= max ? v : ''
      const win =
        b.window === '1' || b.window === '7' || b.window === '30'
          ? b.window
          : '7'
      if (!stack || stack.length > 50)
        return reply({ error: 'stack must be up to 50 skill names' }, 400)
      const prefs = {
        stack,
        place: str(b.place),
        level: str(b.level, 100),
        role: str(b.role, 300),
        work: str(b.work, 40),
        graduate: b.graduate === '1' ? '1' : '',
        no_clearance: b.no_clearance === '1' ? '1' : '',
        window: win,
      }
      if (userId) {
        const at = new Date().toISOString()
        await db
          .prepare(USER_SQL.upsertPreferences)
          .bind(userId, JSON.stringify(prefs), at)
          .run()
        return reply({ updated_at: at })
      }
      return reply({
        updated_at: await put(db, 'preferences', 'default', prefs),
      })
    }
    return reply({ error: 'not found' }, 404)
  }

  if (request.method === 'GET' && path.length === 1) {
    if (userId) {
      const { results } = await db
        .prepare(USER_SQL.listReviews)
        .bind(userId)
        .all<UserReviewRow>()
      return reply({
        reviews: Object.fromEntries(
          results.map((r) => [
            r.job_id,
            { status: r.status, note: r.note, updated_at: r.updated_at },
          ]),
        ),
      })
    }
    const rows = await list(db, 'review')
    return reply({
      reviews: Object.fromEntries(rows.map((r) => [r.key, parse(r)])),
    })
  }
  if (request.method === 'POST' && path.length === 2 && path[1] === 'sync') {
    const b = await readJson(request, 256_000)
    const items = Array.isArray(b?.reviews) ? b.reviews : null
    if (!items || items.length > MAX_SYNC_ITEMS) {
      return reply(
        { error: `reviews array of up to ${MAX_SYNC_ITEMS} items required` },
        400,
      )
    }
    const nowIso = new Date().toISOString()
    let synced = 0
    for (const raw of items) {
      if (!raw || typeof raw !== 'object')
        return reply({ error: 'invalid review item' }, 400)
      const entry = raw as Record<string, unknown>
      const jobId = typeof entry.job_id === 'string' ? entry.job_id : ''
      const status = typeof entry.status === 'string' ? entry.status : ''
      const note = entry.note === undefined ? '' : entry.note
      const updatedAt =
        typeof entry.updated_at === 'string' &&
        !Number.isNaN(Date.parse(entry.updated_at))
          ? new Date(entry.updated_at).toISOString()
          : nowIso
      if (
        !AD_ID.test(jobId) ||
        !STATUSES.includes(status as never) ||
        typeof note !== 'string' ||
        note.length > 4000
      ) {
        return reply({ error: 'invalid review item' }, 400)
      }
      if (userId) {
        const res = await db
          .prepare(USER_SQL.syncReview)
          .bind(userId, jobId, status, note, updatedAt)
          .run()
        if ((res.meta?.changes ?? 0) > 0) synced++
      } else {
        const existing = await db
          .prepare(SQL.get)
          .bind('review', jobId)
          .first<Row>()
        if (!existing || updatedAt > existing.updated_at) {
          await db
            .prepare(SQL.upsert)
            .bind('review', jobId, JSON.stringify({ status, note }), updatedAt)
            .run()
          synced++
        }
      }
    }
    if (userId) {
      const { results } = await db
        .prepare(USER_SQL.listReviews)
        .bind(userId)
        .all<UserReviewRow>()
      return reply({
        synced,
        reviews: Object.fromEntries(
          results.map((r) => [
            r.job_id,
            { status: r.status, note: r.note, updated_at: r.updated_at },
          ]),
        ),
      })
    }
    const rows = await list(db, 'review')
    return reply({
      synced,
      reviews: Object.fromEntries(rows.map((r) => [r.key, parse(r)])),
    })
  }
  if (path.length === 2 && AD_ID.test(path[1])) {
    if (request.method === 'DELETE') {
      if (userId) {
        await db.prepare(USER_SQL.deleteReview).bind(userId, path[1]).run()
      } else {
        await db.prepare(SQL.delete).bind('review', path[1]).run()
      }
      return reply({ deleted: true })
    }
    if (request.method === 'GET') {
      if (userId) {
        const row = await db
          .prepare(USER_SQL.getReview)
          .bind(userId, path[1])
          .first<UserReviewRow>()
        return row
          ? reply({
              status: row.status,
              note: row.note,
              updated_at: row.updated_at,
            })
          : reply({ error: 'not found' }, 404)
      }
      const row = await db.prepare(SQL.get).bind('review', path[1]).first<Row>()
      return row ? reply(parse(row)) : reply({ error: 'not found' }, 404)
    }
    if (request.method === 'PUT') {
      const b = await readJson(request, 8_000)
      const note = b?.note ?? ''
      if (
        !b ||
        !STATUSES.includes(b.status as never) ||
        typeof note !== 'string' ||
        note.length > 4000
      )
        return reply(
          {
            error: `status one of ${STATUSES.join(', ')}, note up to 4,000 characters`,
          },
          400,
        )
      if (userId) {
        const at = new Date().toISOString()
        await db
          .prepare(USER_SQL.upsertReview)
          .bind(userId, path[1], b.status, note, at)
          .run()
        return reply({ updated_at: at })
      }
      return reply({
        updated_at: await put(db, 'review', path[1], {
          status: b.status,
          note,
        }),
      })
    }
  }
  return reply({ error: 'not found' }, 404)
}
