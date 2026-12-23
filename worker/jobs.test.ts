/**
 * The job assistant's routes with an in-memory D1: owner-only reads and writes refused without the
 * owner token, with a wrong token or from another origin, and deleted CV/profile/label routes 404.
 */
import { test } from 'node:test'
import assert from 'node:assert/strict'
import worker, { type Env } from './index.ts'
import { AUTH_SQL, SESSION_COOKIE } from './auth.ts'
import { hex, SQL, USER_SQL, type D1 } from './jobs.ts'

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
    graduate: '1',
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

/** Multi-user in-memory D1 for testing strict tenant isolation across Google sessions. */
function multiUserDb() {
  const users = new Map<
    string,
    {
      id: string
      email: string
      name: string | null
      avatar_url: string | null
    }
  >()
  const sessions = new Map<
    string,
    { session_hash: string; user_id: string; expires_at: string }
  >()
  const reviews = new Map<
    string,
    {
      user_id: string
      job_id: string
      status: string
      note: string
      updated_at: string
    }
  >()
  const prefs = new Map<
    string,
    { user_id: string; preferences_json: string; updated_at: string }
  >()
  const cvs = new Map<
    string,
    {
      user_id: string
      filename: string | null
      profile_json: string
      extracted_text: string | null
      updated_at: string
    }
  >()

  const db: D1 = {
    prepare: (sql) => ({
      bind: (...v) => ({
        run: async () => {
          if (sql === USER_SQL.upsertReview) {
            const k = `${v[0]}\u0000${v[1]}`
            reviews.set(k, {
              user_id: String(v[0]),
              job_id: String(v[1]),
              status: String(v[2]),
              note: String(v[3]),
              updated_at: String(v[4]),
            })
            return { meta: { changes: 1 } }
          }
          if (sql === USER_SQL.syncReview) {
            const k = `${v[0]}\u0000${v[1]}`
            const existing = reviews.get(k)
            if (existing && String(v[4]) <= existing.updated_at) {
              return { meta: { changes: 0 } }
            }
            reviews.set(k, {
              user_id: String(v[0]),
              job_id: String(v[1]),
              status: String(v[2]),
              note: String(v[3]),
              updated_at: String(v[4]),
            })
            return { meta: { changes: 1 } }
          }
          if (sql === USER_SQL.deleteReview) {
            const had = reviews.delete(`${v[0]}\u0000${v[1]}`)
            return { meta: { changes: had ? 1 : 0 } }
          }
          if (sql === USER_SQL.upsertPreferences) {
            prefs.set(String(v[0]), {
              user_id: String(v[0]),
              preferences_json: String(v[1]),
              updated_at: String(v[2]),
            })
            return { meta: { changes: 1 } }
          }
          if (sql === USER_SQL.upsertCv) {
            cvs.set(String(v[0]), {
              user_id: String(v[0]),
              filename: (v[1] as string | null) ?? null,
              profile_json: String(v[2]),
              extracted_text: (v[3] as string | null) ?? null,
              updated_at: String(v[4]),
            })
            return { meta: { changes: 1 } }
          }
          if (sql === USER_SQL.deleteCv) {
            const had = cvs.delete(String(v[0]))
            return { meta: { changes: had ? 1 : 0 } }
          }
          throw new Error(`Unexpected run SQL: ${sql}`)
        },
        first: async <T>() => {
          if (sql === AUTH_SQL.getSessionUser) {
            const s = sessions.get(String(v[0]))
            if (!s) return null
            const u = users.get(s.user_id)
            if (!u) return null
            return { ...u, expires_at: s.expires_at } as T
          }
          if (sql === USER_SQL.getReview) {
            return (reviews.get(`${v[0]}\u0000${v[1]}`) ?? null) as T | null
          }
          if (sql === USER_SQL.getPreferences) {
            return (prefs.get(String(v[0])) ?? null) as T | null
          }
          if (sql === USER_SQL.getCv) {
            return (cvs.get(String(v[0])) ?? null) as T | null
          }
          throw new Error(`Unexpected first SQL: ${sql}`)
        },
        all: async <T>() => {
          if (sql === USER_SQL.listReviews) {
            const found = [...reviews.values()]
              .filter((r) => r.user_id === String(v[0]))
              .sort((a, b) => a.job_id.localeCompare(b.job_id))
            return { results: found as T[] }
          }
          throw new Error(`Unexpected all SQL: ${sql}`)
        },
      }),
    }),
  }

  async function addSession(userId: string, email: string, rawToken: string) {
    users.set(userId, { id: userId, email, name: email, avatar_url: null })
    const hash = await hex(new TextEncoder().encode(rawToken))
    sessions.set(hash, {
      session_hash: hash,
      user_id: userId,
      expires_at: '2099-01-01T00:00:00.000Z',
    })
    return `${SESSION_COOKIE}=${rawToken}`
  }

  return { db, addSession }
}

test('multi-user tenant isolation, DELETE review, and batch POST /api/jobs/reviews/sync', async () => {
  const store = multiUserDb()
  const cookieA = await store.addSession('google:alice', 'alice@test', 'tok-a')
  const cookieB = await store.addSession('google:bob', 'bob@test', 'tok-b')
  const e = env(store.db)

  // Alice saves a review and preferences
  assert.equal(
    (
      await call(e, 'reviews/ad-100', {
        method: 'PUT',
        body: JSON.stringify({ status: 'applied', note: 'Alice private note' }),
        headers: { Cookie: cookieA },
        origin: 'https://site.test',
      })
    ).status,
    200,
  )
  assert.equal(
    (
      await call(e, 'preferences', {
        method: 'PUT',
        body: JSON.stringify({
          stack: ['Python', 'DuckDB'],
          place: 'Stockholm',
        }),
        headers: { Cookie: cookieA },
        origin: 'https://site.test',
      })
    ).status,
    200,
  )

  // Bob cannot see Alice's reviews or preferences
  const bobReviews = await (
    await call(e, 'reviews', { headers: { Cookie: cookieB } })
  ).json()
  assert.deepEqual(bobReviews, { reviews: {} })
  assert.equal(
    (await call(e, 'reviews/ad-100', { headers: { Cookie: cookieB } })).status,
    404,
  )
  const bobPrefs = await (
    await call(e, 'preferences', { headers: { Cookie: cookieB } })
  ).json()
  assert.equal(bobPrefs.preferences, null)

  // Bob deletes ad-100 -> Alice's ad-100 must remain untouched
  assert.equal(
    (
      await call(e, 'reviews/ad-100', {
        method: 'DELETE',
        headers: { Cookie: cookieB },
        origin: 'https://site.test',
      })
    ).status,
    200,
  )
  const aliceStillHas = await (
    await call(e, 'reviews/ad-100', { headers: { Cookie: cookieA } })
  ).json()
  assert.equal(aliceStillHas.status, 'applied')
  assert.equal(aliceStillHas.note, 'Alice private note')

  // Alice deletes her own review -> now 404
  assert.equal(
    (
      await call(e, 'reviews/ad-100', {
        method: 'DELETE',
        headers: { Cookie: cookieA },
        origin: 'https://site.test',
      })
    ).status,
    200,
  )
  assert.equal(
    (await call(e, 'reviews/ad-100', { headers: { Cookie: cookieA } })).status,
    404,
  )

  // Batch sync: latest updated_at wins; >200 items rejected
  const sync1 = await (
    await call(e, 'reviews/sync', {
      method: 'POST',
      headers: { Cookie: cookieB },
      origin: 'https://site.test',
      body: JSON.stringify({
        reviews: [
          {
            job_id: 'ad-200',
            status: 'interesting',
            note: 'newer',
            updated_at: '2026-12-09T12:00:00.000Z',
          },
        ],
      }),
    })
  ).json()
  assert.equal(sync1.synced, 1)
  assert.equal(sync1.reviews['ad-200'].status, 'interesting')

  // Older timestamp does not overwrite newer entry
  const sync2 = await (
    await call(e, 'reviews/sync', {
      method: 'POST',
      headers: { Cookie: cookieB },
      origin: 'https://site.test',
      body: JSON.stringify({
        reviews: [
          {
            job_id: 'ad-200',
            status: 'pass',
            note: 'stale',
            updated_at: '2026-12-08T00:00:00.000Z',
          },
        ],
      }),
    })
  ).json()
  assert.equal(sync2.synced, 0)
  assert.equal(sync2.reviews['ad-200'].status, 'interesting')

  // Over 200 items -> 400
  const tooMany = Array.from({ length: 201 }, (_, i) => ({
    job_id: `ad-${i}`,
    status: 'interesting',
  }))
  assert.equal(
    (
      await call(e, 'reviews/sync', {
        method: 'POST',
        headers: { Cookie: cookieB },
        origin: 'https://site.test',
        body: JSON.stringify({ reviews: tooMany }),
      })
    ).status,
    400,
  )
})

test('PUT/GET/DELETE /api/jobs/cv enforces session auth, 32 KB limit, store_text flag, and tenant isolation', async () => {
  const store = multiUserDb()
  const cookieA = await store.addSession('google:alice', 'alice@test', 'cv-a')
  const cookieB = await store.addSession('google:bob', 'bob@test', 'cv-b')
  const e = env(store.db)

  // Unauthenticated -> 401
  assert.equal((await call(e, 'cv')).status, 401)

  // Save profile without raw text (privacy default)
  const putRes = await call(e, 'cv', {
    method: 'PUT',
    headers: { Cookie: cookieA },
    origin: 'https://site.test',
    body: JSON.stringify({
      filename: 'alice-cv.pdf',
      profile: {
        skills: ['Python', 'SQL', 'dbt'],
        roles: ['data_engineer'],
        experience_level: 'junior',
        preferred_locations: ['Stockholm'],
        work_mode: 'hybrid',
      },
      store_text: false,
      extracted_text: 'should not be persisted',
    }),
  })
  assert.equal(putRes.status, 200)
  const putBody = (await putRes.json()) as { has_text: boolean }
  assert.equal(putBody.has_text, false)

  // Alice reads her CV back; Bob sees null
  const aliceCv = (await (
    await call(e, 'cv', { headers: { Cookie: cookieA } })
  ).json()) as {
    cv: { filename: string; has_text: boolean; profile: { skills: string[] } }
  }
  assert.equal(aliceCv.cv.filename, 'alice-cv.pdf')
  assert.equal(aliceCv.cv.has_text, false)
  assert.deepEqual(aliceCv.cv.profile.skills, ['Python', 'SQL', 'dbt'])

  const bobCv = (await (
    await call(e, 'cv', { headers: { Cookie: cookieB } })
  ).json()) as { cv: unknown }
  assert.equal(bobCv.cv, null)

  // Oversized payload (>32 KB) -> 400
  const huge = await call(e, 'cv', {
    method: 'PUT',
    headers: { Cookie: cookieA },
    origin: 'https://site.test',
    body: JSON.stringify({
      profile: { skills: ['Python'] },
      store_text: true,
      extracted_text: 'x'.repeat(35_000),
    }),
  })
  assert.equal(huge.status, 400)

  // Delete CV -> now null
  assert.equal(
    (
      await call(e, 'cv', {
        method: 'DELETE',
        headers: { Cookie: cookieA },
        origin: 'https://site.test',
      })
    ).status,
    200,
  )
  const afterDel = (await (
    await call(e, 'cv', { headers: { Cookie: cookieA } })
  ).json()) as { cv: unknown }
  assert.equal(afterDel.cv, null)
})
