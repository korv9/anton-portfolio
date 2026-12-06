/**
 * The job assistant's routes with an in-memory D1: owner-only reads and writes refused without the
 * owner token, with a wrong token or from another origin, and deleted CV/profile/label routes 404.
 */
import { test } from 'node:test'
import assert from 'node:assert/strict'
import worker, { type Env } from './index.ts'
import { SQL, type D1 } from './jobs.ts'

const TOKEN = 'owner-secret-token'

function memory(): D1 {
  const rows = new Map<
    string,
    { key: string; value: string; updated_at: string }
  >()
  return {
    prepare: (sql) => ({
      bind: (...v) => ({
        run: async () => {
          assert.equal(sql, SQL.upsert)
          const k = `${v[0]}\u0000${v[1]}`
          rows.set(k, {
            key: String(v[1]),
            value: String(v[2]),
            updated_at: String(v[3]),
          })
          return { meta: { changes: 1 } }
        },
        first: async <T>() => {
          assert.equal(sql, SQL.get)
          return (rows.get(`${v[0]}\u0000${v[1]}`) ?? null) as T | null
        },
        all: async <T>() => {
          assert.equal(sql, SQL.list)
          const found = [...rows.entries()]
            .filter(([k]) => k.startsWith(`${v[0]}\u0000`))
            .map(([, r]) => r)
            .sort((a, b) => a.key.localeCompare(b.key))
          return { results: found as T[] }
        },
      }),
    }),
  }
}

const keys: string[] = []
const env = (db: D1 | null = memory()): Env => ({
  AI: { run: async () => ({}) },
  ASSETS: { fetch: async () => new Response('asset') },
  JOBS_DB: db ?? undefined,
  JOB_ASSIST_TOKEN: TOKEN,
  RATE_LIMITER: {
    limit: async ({ key }) => (keys.push(key), { success: true }),
  },
})

const call = (
  e: Env,
  path: string,
  init: RequestInit & { token?: string; origin?: string } = {},
) => {
  const headers = new Headers(init.headers)
  if (init.token) headers.set('Authorization', `Bearer ${init.token}`)
  if (init.origin) headers.set('Origin', init.origin)
  return worker.fetch(
    new Request(`https://site.test/api/jobs/${path}`, { ...init, headers }),
    e,
  )
}

test('writes need the owner token and the site origin', async () => {
  const e = env()
  const body = JSON.stringify({ status: 'interesting', note: 'read in full' })
  for (const init of [
    {},
    { token: 'wrong' },
    { token: TOKEN, origin: 'https://evil.test' },
  ])
    assert.equal(
      (await call(e, 'reviews/31626862', { method: 'PUT', body, ...init }))
        .status,
      401,
    )
  const read = (path: string) => call(e, path, { token: TOKEN })
  assert.deepEqual(await (await read('reviews')).json(), { reviews: {} })
  const ok = await call(e, 'reviews/31626862', {
    method: 'PUT',
    body,
    token: TOKEN,
    origin: 'https://site.test',
  })
  assert.equal(ok.status, 200)
  const { reviews } = await (await read('reviews')).json()
  assert.equal(reviews['31626862'].status, 'interesting')
  assert.equal(reviews['31626862'].note, 'read in full')
})

test('statuses and notes are owner-only reads; retired CV/profile/label routes return 404', async () => {
  const e = env()
  const body = JSON.stringify({ status: 'applied', note: 'sent cover letter' })
  await call(e, 'reviews/1', { method: 'PUT', body, token: TOKEN })
  for (const path of ['reviews', 'reviews/1'])
    for (const init of [{}, { token: 'wrong' }]) {
      const r = await call(e, path, init)
      assert.equal(r.status, 401, path)
      const text = await r.text()
      assert.ok(!/applied|sent cover letter/.test(text), path)
    }
  for (const [method, path] of [
    ['GET', 'profile'],
    ['PUT', 'profile/draft'],
    ['POST', 'profile/versions'],
    ['GET', 'cv'],
    ['POST', 'cv'],
    ['GET', 'labels'],
    ['PUT', 'labels/1'],
  ] as const) {
    assert.equal(
      (await call(e, path, { method, token: TOKEN })).status,
      404,
      `${method} ${path}`,
    )
  }
})

test('statuses and ids are checked, including 42-char links-<uuid> external ad ids', async () => {
  const e = env()
  const put = (path: string, b: unknown) =>
    call(e, path, { method: 'PUT', body: JSON.stringify(b), token: TOKEN })
  assert.equal((await put('reviews/1', { status: 'hired' })).status, 400)
  for (const status of ['interview', 'offer', 'rejected'])
    assert.equal((await put('reviews/1', { status })).status, 200, status)
  assert.equal((await put('reviews/..%2F', { status: 'pass' })).status, 404)

  const linkId = 'links-123e4567-e89b-12d3-a456-426614174000'
  assert.equal(linkId.length, 42)
  assert.equal(
    (
      await put(`reviews/${linkId}`, {
        status: 'interesting',
        note: 'external board',
      })
    ).status,
    200,
  )
  const single = await call(e, `reviews/${linkId}`, { token: TOKEN })
  assert.equal(single.status, 200)
  const got = await single.json()
  assert.equal(got.status, 'interesting')
  assert.equal(got.note, 'external board')
  assert.ok(got.updated_at)

  const list = await (await call(e, 'reviews', { token: TOKEN })).json()
  assert.equal(list.reviews[linkId].status, 'interesting')
  assert.equal(
    (await call(e, 'reviews/does-not-exist', { token: TOKEN })).status,
    404,
  )
  assert.equal(
    (await put(`reviews/${'a'.repeat(80)}`, { status: 'closed' })).status,
    200,
  )
  assert.equal(
    (await put(`reviews/${'a'.repeat(81)}`, { status: 'closed' })).status,
    404,
  )
})

test('a body declared too large is refused before it is read', async () => {
  const r = await call(env(), 'reviews/1', {
    method: 'PUT',
    body: '{}',
    token: TOKEN,
    headers: { 'Content-Length': '9000000' },
  })
  assert.equal(r.status, 400)
})

test('jobs routes need the rate limiter; reads and writes count apart', async () => {
  const e = env()
  keys.length = 0
  const ip = { 'CF-Connecting-IP': '1.2.3.4' }
  await call(e, 'reviews', { headers: ip })
  await call(e, 'reviews/1', { method: 'PUT', body: '{}', headers: ip })
  assert.deepEqual(keys, ['jobs-read:1.2.3.4', 'jobs-write:1.2.3.4'])
  assert.equal(
    (await call({ ...e, RATE_LIMITER: undefined }, 'reviews')).status,
    503,
  )
})

test('without D1 the routes say so and write nothing', async () => {
  assert.equal((await call(env(null), 'reviews')).status, 503)
})

/** A chunked body with no Content-Length that never ends, and how many bytes were pulled from it. */
function endless() {
  const sent = { bytes: 0 }
  const chunk = new Uint8Array(64_000).fill(0x20)
  const body = new ReadableStream<Uint8Array>({
    pull(c) {
      sent.bytes += chunk.length
      c.enqueue(chunk)
    },
  })
  return { body, sent }
}

test(
  'an undeclared body is cut off at the limit, not read to the end',
  { timeout: 5000 },
  async () => {
    const e = env()
    {
      const { body, sent } = endless()
      const r = await call(e, 'reviews/31626862', {
        method: 'PUT',
        body,
        token: TOKEN,
        headers: { 'Content-Type': 'application/json' },
        duplex: 'half',
      } as RequestInit)
      assert.equal(r.status, 400)
      assert.ok(sent.bytes < 2_000_000 + 200_000)
    }
    const { body, sent } = endless()
    const r = await worker.fetch(
      new Request('https://site.test/api/embed', {
        method: 'POST',
        body,
        duplex: 'half',
      } as RequestInit),
      e,
    )
    assert.equal(r.status, 400)
    assert.ok(sent.bytes < 400_000)
  },
)

test('preferences require owner token, persist stack/scope/window, and reject invalid payloads', async () => {
  const e = env()
  assert.equal((await call(e, 'preferences')).status, 401)
  assert.equal(
    (
      await call(e, 'preferences', {
        method: 'PUT',
        body: JSON.stringify({ stack: ['Python'] }),
      })
    ).status,
    401,
  )
  const initial = await (await call(e, 'preferences', { token: TOKEN })).json()
  assert.equal(initial.preferences, null)

  assert.equal(
    (
      await call(e, 'preferences', {
        method: 'PUT',
        body: JSON.stringify({ stack: 'not-an-array' }),
        token: TOKEN,
      })
    ).status,
    400,
  )

  const payload = {
    stack: ['Python', 'SQL', 'Power BI'],
    place: 'Stockholm',
    level: 'up_to_3',
    role: '',
    work: '',
    no_clearance: '',
    window: '30',
  }
  const saved = await call(e, 'preferences', {
    method: 'PUT',
    body: JSON.stringify(payload),
    token: TOKEN,
    origin: 'https://site.test',
  })
  assert.equal(saved.status, 200)
  const got = await (await call(e, 'preferences', { token: TOKEN })).json()
  assert.deepEqual(got.preferences.stack, ['Python', 'SQL', 'Power BI'])
  assert.equal(got.preferences.place, 'Stockholm')
  assert.equal(got.preferences.level, 'up_to_3')
  assert.equal(got.preferences.window, '30')
  assert.ok(got.preferences.updated_at)
})
