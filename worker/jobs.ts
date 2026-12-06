/**
 * The job assistant's owner records in D1 (docs/products/jobs/job-assistant.md). Both reads and
 * writes need the Worker secret JOB_ASSIST_TOKEN as a bearer token, compared in constant time, and
 * writes come from the site's own origin or from no browser at all.
 *
 * One table, records(kind, key, value, updated_at), holds the active kinds:
 *   review       key = ad id; {status, note}
 *   preferences  key = 'default'; {stack, place, level, role, work, no_clearance, window}
 */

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
}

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

export async function jobs(request: Request, env: JobsEnv): Promise<Response> {
  const db = env.JOBS_DB
  if (!db)
    return reply({ error: 'job assistant storage is not configured' }, 503)
  const path = new URL(request.url).pathname
    .slice('/api/jobs/'.length)
    .split('/')
  const isReviews = path[0] === 'reviews' && path.length <= 2
  const isPrefs = path[0] === 'preferences' && path.length === 1
  if (!isReviews && !isPrefs) return reply({ error: 'not found' }, 404)
  // Statuses, notes and saved preferences are private to the owner.
  if (!(await owner(request, env)))
    return reply({ error: 'owner token required' }, 401)

  if (isPrefs) {
    if (request.method === 'GET') {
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
        level: str(b.level, 40),
        role: str(b.role, 60),
        work: str(b.work, 40),
        no_clearance: b.no_clearance === '1' ? '1' : '',
        window: win,
      }
      return reply({
        updated_at: await put(db, 'preferences', 'default', prefs),
      })
    }
    return reply({ error: 'not found' }, 404)
  }

  if (request.method === 'GET' && path.length === 1) {
    const rows = await list(db, 'review')
    return reply({
      reviews: Object.fromEntries(rows.map((r) => [r.key, parse(r)])),
    })
  }
  if (path.length === 2 && AD_ID.test(path[1])) {
    if (request.method === 'GET') {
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
