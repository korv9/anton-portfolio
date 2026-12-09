/**
 * Unit tests for Google OAuth 2.0 (PKCE) & multi-user D1 sessions (worker/auth.ts):
 * - Full PKCE login -> token exchange -> RSA JWKS id_token verification -> session cookie -> /api/auth/me
 * - State mismatch, tampered/expired state cookie, bad id_token claims/signature
 * - Session expiry, same-origin CSRF check on logout, and session deletion
 * - Idempotent owner migration from legacy `records` on OWNER_GOOGLE_EMAIL login
 * - Multi-user isolation on /api/jobs/reviews and /api/jobs/preferences + rate-limit fail-closed
 */
import { test } from 'node:test'
import assert from 'node:assert/strict'
import worker, { type Env } from './index.ts'
import {
  auth,
  AUTH_SQL,
  clearJwksCacheForTests,
  OAUTH_STATE_COOKIE,
  SESSION_COOKIE,
  sha256Base64Url,
  type AuthEnv,
} from './auth.ts'
import { jobs, SQL, USER_SQL, type D1 } from './jobs.ts'

const CLIENT_ID = 'test-google-client-id.apps.googleusercontent.com'
const CLIENT_SECRET = 'test-google-client-secret'
const OWNER_EMAIL = 'anton@example.com'
const KID = 'google-test-key-1'

type UserRec = {
  id: string
  email: string
  name: string | null
  avatar_url: string | null
  created_at: string
  last_login_at: string
}
type SessionRec = {
  session_hash: string
  user_id: string
  expires_at: string
  created_at: string
}
type ReviewRec = {
  user_id: string
  job_id: string
  status: string
  note: string
  updated_at: string
}
type PrefsRec = {
  user_id: string
  preferences_json: string
  updated_at: string
}
type LegacyRec = {
  kind: string
  key: string
  value: string
  updated_at: string
}

/** In-memory D1 supporting both legacy `records` and Phase A multi-user tables. */
function memoryDb() {
  const users = new Map<string, UserRec>()
  const sessions = new Map<string, SessionRec>()
  const reviews = new Map<string, ReviewRec>()
  const prefs = new Map<string, PrefsRec>()
  const legacy = new Map<string, LegacyRec>()

  const db: D1 = {
    prepare: (sql) => ({
      bind: (...v) => ({
        run: async () => {
          if (sql === AUTH_SQL.upsertUser) {
            const id = String(v[0])
            const existing = users.get(id)
            users.set(id, {
              id,
              email: String(v[1]),
              name: (v[2] as string | null) ?? null,
              avatar_url: (v[3] as string | null) ?? null,
              created_at: existing?.created_at ?? String(v[4]),
              last_login_at: String(v[5]),
            })
            return { meta: { changes: 1 } }
          }
          if (sql === AUTH_SQL.insertSession) {
            sessions.set(String(v[0]), {
              session_hash: String(v[0]),
              user_id: String(v[1]),
              expires_at: String(v[2]),
              created_at: String(v[3]),
            })
            return { meta: { changes: 1 } }
          }
          if (sql === AUTH_SQL.deleteSession) {
            const had = sessions.delete(String(v[0]))
            return { meta: { changes: had ? 1 : 0 } }
          }
          if (sql === AUTH_SQL.deleteUser) {
            const uid = String(v[0])
            const had = users.delete(uid)
            for (const [k, s] of sessions)
              if (s.user_id === uid) sessions.delete(k)
            for (const [k, r] of reviews)
              if (r.user_id === uid) reviews.delete(k)
            prefs.delete(uid)
            return { meta: { changes: had ? 1 : 0 } }
          }
          if (sql === AUTH_SQL.migrateReview) {
            const k = `${v[0]}\u0000${v[1]}`
            if (reviews.has(k)) return { meta: { changes: 0 } }
            reviews.set(k, {
              user_id: String(v[0]),
              job_id: String(v[1]),
              status: String(v[2]),
              note: String(v[3]),
              updated_at: String(v[4]),
            })
            return { meta: { changes: 1 } }
          }
          if (sql === AUTH_SQL.migratePreferences) {
            const uid = String(v[0])
            if (prefs.has(uid)) return { meta: { changes: 0 } }
            prefs.set(uid, {
              user_id: uid,
              preferences_json: String(v[1]),
              updated_at: String(v[2]),
            })
            return { meta: { changes: 1 } }
          }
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
          if (sql === USER_SQL.upsertPreferences) {
            prefs.set(String(v[0]), {
              user_id: String(v[0]),
              preferences_json: String(v[1]),
              updated_at: String(v[2]),
            })
            return { meta: { changes: 1 } }
          }
          if (sql === SQL.upsert) {
            const k = `${v[0]}\u0000${v[1]}`
            legacy.set(k, {
              kind: String(v[0]),
              key: String(v[1]),
              value: String(v[2]),
              updated_at: String(v[3]),
            })
            return { meta: { changes: 1 } }
          }
          throw new Error(`Unexpected run SQL: ${sql}`)
        },
        first: async <T>() => {
          if (sql === AUTH_SQL.getSessionUser) {
            const s = sessions.get(String(v[0]))
            if (!s) return null
            const u = users.get(s.user_id)
            if (!u) return null
            return {
              id: u.id,
              email: u.email,
              name: u.name,
              avatar_url: u.avatar_url,
              expires_at: s.expires_at,
            } as T
          }
          if (sql === USER_SQL.getReview) {
            return (reviews.get(`${v[0]}\u0000${v[1]}`) ?? null) as T | null
          }
          if (sql === USER_SQL.getPreferences) {
            return (prefs.get(String(v[0])) ?? null) as T | null
          }
          if (sql === SQL.get) {
            const row = legacy.get(`${v[0]}\u0000${v[1]}`)
            return (
              row
                ? { key: row.key, value: row.value, updated_at: row.updated_at }
                : null
            ) as T | null
          }
          throw new Error(`Unexpected first SQL: ${sql}`)
        },
        all: async <T>() => {
          if (sql === AUTH_SQL.listLegacyRecords || sql === SQL.list) {
            const found = [...legacy.values()]
              .filter((r) => r.kind === String(v[0]))
              .map((r) => ({
                key: r.key,
                value: r.value,
                updated_at: r.updated_at,
              }))
              .sort((a, b) => a.key.localeCompare(b.key))
            return { results: found as T[] }
          }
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
  return { db, users, sessions, reviews, prefs, legacy }
}

function b64url(input: string | Uint8Array): string {
  const bytes =
    typeof input === 'string' ? new TextEncoder().encode(input) : input
  let bin = ''
  for (let i = 0; i < bytes.length; i++) bin += String.fromCharCode(bytes[i])
  return btoa(bin).replace(/\+/g, '-').replace(/\//g, '_').replace(/=+$/, '')
}

async function generateRsaPair() {
  const pair = await crypto.subtle.generateKey(
    {
      name: 'RSASSA-PKCS1-v1_5',
      modulusLength: 2048,
      publicExponent: new Uint8Array([1, 0, 1]),
      hash: 'SHA-256',
    },
    true,
    ['sign', 'verify'],
  )
  const pubJwk = (await crypto.subtle.exportKey(
    'jwk',
    pair.publicKey,
  )) as JsonWebKey & { kid?: string; alg?: string; use?: string }
  pubJwk.kid = KID
  pubJwk.alg = 'RS256'
  pubJwk.use = 'sig'
  return { privateKey: pair.privateKey, pubJwk }
}

async function signJwt(
  privateKey: CryptoKey,
  payload: Record<string, unknown>,
  kid = KID,
): Promise<string> {
  const header = b64url(JSON.stringify({ alg: 'RS256', typ: 'JWT', kid }))
  const body = b64url(JSON.stringify(payload))
  const sig = await crypto.subtle.sign(
    'RSASSA-PKCS1-v1_5',
    privateKey,
    new TextEncoder().encode(`${header}.${body}`),
  )
  return `${header}.${body}.${b64url(new Uint8Array(sig))}`
}

function getSetCookies(res: Response): string[] {
  const h = res.headers as Headers & { getSetCookie?: () => string[] }
  if (typeof h.getSetCookie === 'function') return h.getSetCookie()
  const single = res.headers.get('Set-Cookie')
  return single ? [single] : []
}

function cookiePair(setCookies: string[], name: string): string | null {
  for (const c of setCookies) {
    const first = c.split(';')[0]
    if (first.startsWith(`${name}=`)) return first
  }
  return null
}

test('full PKCE Google login, JWKS id_token verification, session cookie, /api/auth/me, and logout', async () => {
  clearJwksCacheForTests()
  const { privateKey, pubJwk } = await generateRsaPair()
  const store = memoryDb()
  const authEnv: AuthEnv = {
    JOBS_DB: store.db,
    GOOGLE_CLIENT_ID: CLIENT_ID,
    GOOGLE_CLIENT_SECRET: CLIENT_SECRET,
  }
  let nowMs = Date.parse('2026-12-09T10:00:00Z')
  const now = () => new Date(nowMs)

  // 1. Guest /api/auth/me returns { user: null } with 200
  const guestMe = await auth(
    new Request('https://site.test/api/auth/me'),
    authEnv,
    { now },
  )
  assert.equal(guestMe.status, 200)
  assert.deepEqual(await guestMe.json(), { user: null })

  // 2. Start login -> redirect to Google with PKCE S256 & signed HttpOnly state cookie
  const loginRes = await auth(
    new Request('https://site.test/api/auth/google/login?next=/%23jobbricks'),
    authEnv,
    { now },
  )
  assert.equal(loginRes.status, 302)
  assert.equal(loginRes.headers.get('Cache-Control'), 'no-store')
  const loc = new URL(loginRes.headers.get('Location')!)
  assert.equal(loc.origin, 'https://accounts.google.com')
  assert.equal(loc.searchParams.get('client_id'), CLIENT_ID)
  assert.equal(loc.searchParams.get('code_challenge_method'), 'S256')
  assert.equal(loc.searchParams.get('scope'), 'openid email profile')
  const state = loc.searchParams.get('state')!
  const challenge = loc.searchParams.get('code_challenge')!
  assert.ok(state.length >= 32)
  assert.ok(challenge.length >= 32)

  const loginCookies = getSetCookies(loginRes)
  const stateCookie = cookiePair(loginCookies, OAUTH_STATE_COOKIE)
  assert.ok(stateCookie)
  assert.match(loginCookies[0], /HttpOnly/i)
  assert.match(loginCookies[0], /Secure/i)
  assert.match(loginCookies[0], /SameSite=Lax/i)
  assert.match(loginCookies[0], /Max-Age=600/i)

  // 3. Callback exchanges code + PKCE code_verifier & verifies RSA id_token against JWKS
  let capturedVerifier = ''
  const idToken = await signJwt(privateKey, {
    iss: 'https://accounts.google.com',
    aud: CLIENT_ID,
    sub: '108293847561234',
    email: 'user@example.com',
    email_verified: true,
    name: 'Test User',
    picture: 'https://lh3.googleusercontent.com/a/photo',
    exp: Math.floor(nowMs / 1000) + 3600,
  })
  const mockFetch: typeof fetch = async (input, init) => {
    const u = typeof input === 'string' ? input : input.toString()
    if (u.startsWith('https://oauth2.googleapis.com/token')) {
      const form = new URLSearchParams(String(init?.body ?? ''))
      capturedVerifier = form.get('code_verifier') ?? ''
      assert.equal(form.get('code'), 'auth-code-123')
      assert.equal(form.get('client_id'), CLIENT_ID)
      assert.equal(form.get('client_secret'), CLIENT_SECRET)
      return Response.json({ id_token: idToken })
    }
    if (u.startsWith('https://www.googleapis.com/oauth2/v3/certs')) {
      return Response.json({ keys: [pubJwk] })
    }
    throw new Error(`Unexpected fetch: ${u}`)
  }

  const cbRes = await auth(
    new Request(
      `https://site.test/api/auth/google/callback?code=auth-code-123&state=${encodeURIComponent(state)}`,
      { headers: { Cookie: stateCookie } },
    ),
    authEnv,
    { fetch: mockFetch, now },
  )
  assert.equal(cbRes.status, 302)
  assert.equal(cbRes.headers.get('Location'), '/#jobbricks')
  // Verify PKCE code_verifier hashes to the original code_challenge
  assert.equal(await sha256Base64Url(capturedVerifier), challenge)

  const cbCookies = getSetCookies(cbRes)
  const sessionCookie = cookiePair(cbCookies, SESSION_COOKIE)
  assert.ok(sessionCookie)
  // Raw session token must NOT be stored in D1; only its SHA-256 hash is stored
  const rawToken = sessionCookie.slice(`${SESSION_COOKIE}=`.length)
  assert.equal(store.sessions.has(rawToken), false)
  assert.equal(store.sessions.size, 1)

  // 4. /api/auth/me now returns the logged-in user
  const authedMe = await auth(
    new Request('https://site.test/api/auth/me', {
      headers: { Cookie: sessionCookie },
    }),
    authEnv,
    { now },
  )
  assert.equal(authedMe.status, 200)
  assert.deepEqual(await authedMe.json(), {
    user: {
      id: 'google:108293847561234',
      email: 'user@example.com',
      name: 'Test User',
      avatar_url: 'https://lh3.googleusercontent.com/a/photo',
    },
  })

  // 5. Foreign origin on POST /api/auth/logout is refused (403)
  const badLogout = await auth(
    new Request('https://site.test/api/auth/logout', {
      method: 'POST',
      headers: { Cookie: sessionCookie, Origin: 'https://evil.test' },
    }),
    authEnv,
    { now },
  )
  assert.equal(badLogout.status, 403)
  assert.equal(store.sessions.size, 1)

  // 6. Same-origin POST /api/auth/logout deletes session and clears cookie
  const okLogout = await auth(
    new Request('https://site.test/api/auth/logout', {
      method: 'POST',
      headers: { Cookie: sessionCookie, Origin: 'https://site.test' },
    }),
    authEnv,
    { now },
  )
  assert.equal(okLogout.status, 200)
  assert.equal(store.sessions.size, 0)
  assert.match(getSetCookies(okLogout)[0], /Max-Age=0/i)

  const afterLogoutMe = await auth(
    new Request('https://site.test/api/auth/me', {
      headers: { Cookie: sessionCookie },
    }),
    authEnv,
    { now },
  )
  assert.deepEqual(await afterLogoutMe.json(), { user: null })
})

test('PKCE state mismatch, tampered state cookie, expired state cookie, and invalid id_token are rejected', async () => {
  clearJwksCacheForTests()
  const { privateKey, pubJwk } = await generateRsaPair()
  const store = memoryDb()
  const authEnv: AuthEnv = {
    JOBS_DB: store.db,
    GOOGLE_CLIENT_ID: CLIENT_ID,
    GOOGLE_CLIENT_SECRET: CLIENT_SECRET,
  }
  let nowMs = Date.parse('2026-12-09T10:00:00Z')
  const now = () => new Date(nowMs)

  const loginRes = await auth(
    new Request('https://site.test/api/auth/google/login'),
    authEnv,
    { now },
  )
  const state = new URL(loginRes.headers.get('Location')!).searchParams.get(
    'state',
  )!
  const stateCookie = cookiePair(getSetCookies(loginRes), OAUTH_STATE_COOKIE)!

  // State mismatch -> 400
  const mismatch = await auth(
    new Request(
      'https://site.test/api/auth/google/callback?code=c&state=wrong-state',
      { headers: { Cookie: stateCookie } },
    ),
    authEnv,
    { now },
  )
  assert.equal(mismatch.status, 400)

  // Tampered cookie -> 400
  const tampered = await auth(
    new Request(
      `https://site.test/api/auth/google/callback?code=c&state=${encodeURIComponent(state)}`,
      { headers: { Cookie: `${stateCookie}tampered` } },
    ),
    authEnv,
    { now },
  )
  assert.equal(tampered.status, 400)

  // Expired state cookie (>10 min) -> 400
  const expiredState = await auth(
    new Request(
      `https://site.test/api/auth/google/callback?code=c&state=${encodeURIComponent(state)}`,
      { headers: { Cookie: stateCookie } },
    ),
    authEnv,
    { now: () => new Date(nowMs + 601_000) },
  )
  assert.equal(expiredState.status, 400)

  // Unverified email in id_token -> 401
  const badClaimsToken = await signJwt(privateKey, {
    iss: 'https://accounts.google.com',
    aud: CLIENT_ID,
    sub: '999',
    email: 'unverified@example.com',
    email_verified: false,
    exp: Math.floor(nowMs / 1000) + 3600,
  })
  const mockFetchBad: typeof fetch = async (input) => {
    const u = typeof input === 'string' ? input : input.toString()
    if (u.startsWith('https://oauth2.googleapis.com/token')) {
      return Response.json({ id_token: badClaimsToken })
    }
    return Response.json({ keys: [pubJwk] })
  }
  const rejected = await auth(
    new Request(
      `https://site.test/api/auth/google/callback?code=c&state=${encodeURIComponent(state)}`,
      { headers: { Cookie: stateCookie } },
    ),
    authEnv,
    { fetch: mockFetchBad, now },
  )
  assert.equal(rejected.status, 401)
  assert.equal(store.sessions.size, 0)
})

test('expired sessions are rejected and owner login idempotently migrates legacy records with multi-user isolation', async () => {
  clearJwksCacheForTests()
  const { privateKey, pubJwk } = await generateRsaPair()
  const store = memoryDb()
  // Seed legacy `records` table with owner data
  store.legacy.set('review\u000031626862', {
    kind: 'review',
    key: '31626862',
    value: JSON.stringify({ status: 'applied', note: 'legacy note' }),
    updated_at: '2026-11-01T12:00:00.000Z',
  })
  store.legacy.set('preferences\u0000default', {
    kind: 'preferences',
    key: 'default',
    value: JSON.stringify({ stack: ['Python', 'dbt'], place: 'Stockholm' }),
    updated_at: '2026-11-01T12:00:00.000Z',
  })

  const authEnv: AuthEnv = {
    JOBS_DB: store.db,
    GOOGLE_CLIENT_ID: CLIENT_ID,
    GOOGLE_CLIENT_SECRET: CLIENT_SECRET,
    OWNER_GOOGLE_EMAIL: OWNER_EMAIL,
  }
  let nowMs = Date.parse('2026-12-09T10:00:00Z')
  const now = () => new Date(nowMs)

  async function loginAs(sub: string, email: string): Promise<string> {
    const loginRes = await auth(
      new Request('https://site.test/api/auth/google/login'),
      authEnv,
      { now },
    )
    const state = new URL(loginRes.headers.get('Location')!).searchParams.get(
      'state',
    )!
    const stateCookie = cookiePair(getSetCookies(loginRes), OAUTH_STATE_COOKIE)!
    const idToken = await signJwt(privateKey, {
      iss: 'https://accounts.google.com',
      aud: CLIENT_ID,
      sub,
      email,
      email_verified: true,
      name: email,
      exp: Math.floor(nowMs / 1000) + 3600,
    })
    const cbRes = await auth(
      new Request(
        `https://site.test/api/auth/google/callback?code=ok&state=${encodeURIComponent(state)}`,
        { headers: { Cookie: stateCookie } },
      ),
      authEnv,
      {
        now,
        fetch: async (input) => {
          const u = typeof input === 'string' ? input : input.toString()
          if (u.startsWith('https://oauth2.googleapis.com/token'))
            return Response.json({ id_token: idToken })
          return Response.json({ keys: [pubJwk] })
        },
      },
    )
    assert.equal(cbRes.status, 302)
    return cookiePair(getSetCookies(cbRes), SESSION_COOKIE)!
  }

  // Owner logs in -> legacy review & preferences migrated to user_job_reviews & user_preferences
  const ownerCookie = await loginAs('owner-sub-1', OWNER_EMAIL)
  const ownerReviewsRes = await jobs(
    new Request('https://site.test/api/jobs/reviews', {
      headers: { Cookie: ownerCookie },
    }),
    authEnv,
  )
  assert.equal(ownerReviewsRes.status, 200)
  const ownerReviews = (await ownerReviewsRes.json()) as {
    reviews: Record<string, { status: string; note: string }>
  }
  assert.equal(ownerReviews.reviews['31626862'].status, 'applied')
  assert.equal(ownerReviews.reviews['31626862'].note, 'legacy note')

  const ownerPrefsRes = await jobs(
    new Request('https://site.test/api/jobs/preferences', {
      headers: { Cookie: ownerCookie },
    }),
    authEnv,
  )
  const ownerPrefs = (await ownerPrefsRes.json()) as {
    preferences: { stack: string[] }
  }
  assert.deepEqual(ownerPrefs.preferences.stack, ['Python', 'dbt'])

  // Owner updates the migrated review; logging in again must NOT overwrite the newer edit
  await jobs(
    new Request('https://site.test/api/jobs/reviews/31626862', {
      method: 'PUT',
      headers: { Cookie: ownerCookie, Origin: 'https://site.test' },
      body: JSON.stringify({ status: 'interview', note: 'updated note' }),
    }),
    authEnv,
  )
  await loginAs('owner-sub-1', OWNER_EMAIL)
  const afterSecondLogin = (await (
    await jobs(
      new Request('https://site.test/api/jobs/reviews/31626862', {
        headers: { Cookie: ownerCookie },
      }),
      authEnv,
    )
  ).json()) as { status: string; note: string }
  assert.equal(afterSecondLogin.status, 'interview')
  assert.equal(afterSecondLogin.note, 'updated note')

  // Another user logs in -> sees an empty review list (strict multi-user isolation)
  const otherCookie = await loginAs('other-sub-2', 'other@example.com')
  const otherReviews = (await (
    await jobs(
      new Request('https://site.test/api/jobs/reviews', {
        headers: { Cookie: otherCookie },
      }),
      authEnv,
    )
  ).json()) as { reviews: Record<string, unknown> }
  assert.deepEqual(otherReviews.reviews, {})

  // Advance clock past 30-day session TTL -> session is expired
  const expiredMe = await auth(
    new Request('https://site.test/api/auth/me', {
      headers: { Cookie: ownerCookie },
    }),
    authEnv,
    { now: () => new Date(nowMs + 31 * 24 * 60 * 60 * 1000) },
  )
  assert.deepEqual(await expiredMe.json(), { user: null })
})

test('/api/auth/* fails closed without RATE_LIMITER and enforces rate limits in worker/index.ts', async () => {
  const baseEnv: Env = {
    ASSETS: { fetch: async () => new Response('asset') },
  }
  const noLimiter = await worker.fetch(
    new Request('https://site.test/api/auth/me'),
    baseEnv,
  )
  assert.equal(noLimiter.status, 503)

  const limited = await worker.fetch(
    new Request('https://site.test/api/auth/me'),
    { ...baseEnv, RATE_LIMITER: { limit: async () => ({ success: false }) } },
  )
  assert.equal(limited.status, 429)

  const ok = await worker.fetch(new Request('https://site.test/api/auth/me'), {
    ...baseEnv,
    RATE_LIMITER: { limit: async () => ({ success: true }) },
  })
  assert.equal(ok.status, 200)
  assert.deepEqual(await ok.json(), { user: null })
})

test('DELETE /api/auth/account enforces CSRF & session auth and cascade-deletes all user data', async () => {
  clearJwksCacheForTests()
  const { privateKey, pubJwk } = await generateRsaPair()
  const store = memoryDb()
  const authEnv: AuthEnv = {
    JOBS_DB: store.db,
    GOOGLE_CLIENT_ID: CLIENT_ID,
    GOOGLE_CLIENT_SECRET: CLIENT_SECRET,
  }
  const nowMs = Date.parse('2026-12-09T10:00:00Z')
  const now = () => new Date(nowMs)

  // Login to get a real session
  const loginRes = await auth(
    new Request('https://site.test/api/auth/google/login'),
    authEnv,
    { now },
  )
  const state = new URL(loginRes.headers.get('Location')!).searchParams.get(
    'state',
  )!
  const stateCookie = cookiePair(getSetCookies(loginRes), OAUTH_STATE_COOKIE)!
  const idToken = await signJwt(privateKey, {
    iss: 'https://accounts.google.com',
    aud: CLIENT_ID,
    sub: 'gdpr-user-1',
    email: 'gdpr@example.com',
    email_verified: true,
    exp: Math.floor(nowMs / 1000) + 3600,
  })
  const cbRes = await auth(
    new Request(
      `https://site.test/api/auth/google/callback?code=c&state=${encodeURIComponent(state)}`,
      { headers: { Cookie: stateCookie } },
    ),
    authEnv,
    {
      now,
      fetch: async (input) => {
        const u = typeof input === 'string' ? input : input.toString()
        if (u.startsWith('https://oauth2.googleapis.com/token'))
          return Response.json({ id_token: idToken })
        return Response.json({ keys: [pubJwk] })
      },
    },
  )
  const sessionCookie = cookiePair(getSetCookies(cbRes), SESSION_COOKIE)!

  // Add a review for this user
  await jobs(
    new Request('https://site.test/api/jobs/reviews/ad-99', {
      method: 'PUT',
      headers: { Cookie: sessionCookie, Origin: 'https://site.test' },
      body: JSON.stringify({ status: 'applied', note: 'hello' }),
    }),
    authEnv,
  )
  assert.equal(store.users.size, 1)
  assert.equal(store.sessions.size, 1)
  assert.equal(store.reviews.size, 1)

  // Foreign origin -> 403; unauthenticated -> 401
  assert.equal(
    (
      await auth(
        new Request('https://site.test/api/auth/account', {
          method: 'DELETE',
          headers: { Cookie: sessionCookie, Origin: 'https://evil.test' },
        }),
        authEnv,
        { now },
      )
    ).status,
    403,
  )
  assert.equal(
    (
      await auth(
        new Request('https://site.test/api/auth/account', {
          method: 'DELETE',
          headers: { Origin: 'https://site.test' },
        }),
        authEnv,
        { now },
      )
    ).status,
    401,
  )

  // Authenticated same-origin DELETE -> cascades user, sessions, reviews and clears cookie
  const delRes = await auth(
    new Request('https://site.test/api/auth/account', {
      method: 'DELETE',
      headers: { Cookie: sessionCookie, Origin: 'https://site.test' },
    }),
    authEnv,
    { now },
  )
  assert.equal(delRes.status, 200)
  assert.equal(store.users.size, 0)
  assert.equal(store.sessions.size, 0)
  assert.equal(store.reviews.size, 0)
  assert.match(getSetCookies(delRes)[0], /Max-Age=0/i)
})
