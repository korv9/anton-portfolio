/**
 * Google OAuth 2.0 (Authorization Code Flow with PKCE) and HttpOnly D1 session management
 * for jobBricks multi-user accounts. Uses only Web Crypto APIs (no external auth libraries).
 *
 * Endpoints:
 *   GET  /api/auth/google/login     Starts PKCE flow with HMAC-signed __Host-oauth_state cookie
 *   GET  /api/auth/google/callback  Verifies state & Google ID token (JWKS), creates session
 *   GET  /api/auth/me               Returns { user } or { user: null } (always 200)
 *   POST /api/auth/logout           Same-origin protected; deletes D1 session & clears cookie
 */
import { hex, reply, STATUSES, type D1, type JobsEnv } from './jobs.ts'

export type AuthEnv = JobsEnv & {
  GOOGLE_CLIENT_ID?: string
  GOOGLE_CLIENT_SECRET?: string
  /** Optional dedicated HMAC key for signing the OAuth state cookie; falls back to GOOGLE_CLIENT_SECRET. */
  AUTH_COOKIE_SECRET?: string
  /** Optional verified Google email that triggers idempotent migration from legacy `records` on login. */
  OWNER_GOOGLE_EMAIL?: string
  /** Optional user id (e.g. `google:<sub>`) mapping legacy Bearer JOB_ASSIST_TOKEN calls to multi-user tables. */
  OWNER_USER_ID?: string
}

export type AuthUser = {
  id: string
  email: string
  name: string | null
  avatar_url: string | null
}

export type Actor =
  | { kind: 'session'; userId: string; user: AuthUser }
  | { kind: 'owner_token'; userId: string | null }

export type AuthDeps = {
  fetch?: typeof fetch
  now?: () => Date
}

export const SESSION_COOKIE = '__Host-session'
export const OAUTH_STATE_COOKIE = '__Host-oauth_state'
const OAUTH_STATE_TTL_SECONDS = 600 // 10 minutes
const SESSION_TTL_SECONDS = 30 * 24 * 60 * 60 // 30 days
const GOOGLE_AUTH_URL = 'https://accounts.google.com/o/oauth2/v2/auth'
const GOOGLE_TOKEN_URL = 'https://oauth2.googleapis.com/token'
const GOOGLE_JWKS_URL = 'https://www.googleapis.com/oauth2/v3/certs'
const AD_ID = /^[0-9A-Za-z_-]{1,80}$/

export const AUTH_SQL = {
  upsertUser:
    'insert into users (id, email, name, avatar_url, created_at, last_login_at) values (?, ?, ?, ?, ?, ?) ' +
    'on conflict (id) do update set email = excluded.email, name = excluded.name, avatar_url = excluded.avatar_url, last_login_at = excluded.last_login_at',
  insertSession:
    'insert into sessions (session_hash, user_id, expires_at, created_at) values (?, ?, ?, ?)',
  getSessionUser:
    'select u.id, u.email, u.name, u.avatar_url, s.expires_at ' +
    'from sessions s join users u on u.id = s.user_id ' +
    'where s.session_hash = ?',
  deleteSession: 'delete from sessions where session_hash = ?',
  deleteUser: 'delete from users where id = ?',
  listLegacyRecords:
    'select key, value, updated_at from records where kind = ? order by key',
  migrateReview:
    'insert or ignore into user_job_reviews (user_id, job_id, status, note, updated_at) values (?, ?, ?, ?, ?)',
  migratePreferences:
    'insert or ignore into user_preferences (user_id, preferences_json, updated_at) values (?, ?, ?)',
}

const enc = new TextEncoder()
const dec = new TextDecoder()

function toBase64Url(bytes: Uint8Array): string {
  let bin = ''
  for (let i = 0; i < bytes.length; i++) bin += String.fromCharCode(bytes[i])
  return btoa(bin).replace(/\+/g, '-').replace(/\//g, '_').replace(/=+$/, '')
}

function fromBase64Url(str: string): Uint8Array | null {
  if (!/^[A-Za-z0-9_-]+$/.test(str)) return null
  const padded =
    str.replace(/-/g, '+').replace(/_/g, '/') +
    '='.repeat((4 - (str.length % 4)) % 4)
  try {
    const bin = atob(padded)
    const out = new Uint8Array(bin.length)
    for (let i = 0; i < bin.length; i++) out[i] = bin.charCodeAt(i)
    return out
  } catch {
    return null
  }
}

function randomToken(byteLen = 32): string {
  const bytes = new Uint8Array(byteLen)
  crypto.getRandomValues(bytes)
  return toBase64Url(bytes)
}

export async function sha256Base64Url(text: string): Promise<string> {
  const digest = await crypto.subtle.digest('SHA-256', enc.encode(text))
  return toBase64Url(new Uint8Array(digest))
}

export async function timingSafeStringEqual(
  a: string,
  b: string,
): Promise<boolean> {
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

function parseCookies(header: string | null): Map<string, string> {
  const map = new Map<string, string>()
  if (!header) return map
  for (const part of header.split(';')) {
    const idx = part.indexOf('=')
    if (idx <= 0) continue
    const name = part.slice(0, idx).trim()
    const val = part.slice(idx + 1).trim()
    if (name && !map.has(name)) map.set(name, val)
  }
  return map
}

function formatCookie(name: string, value: string, maxAge: number): string {
  return `${name}=${value}; HttpOnly; Secure; SameSite=Lax; Path=/; Max-Age=${maxAge}`
}

function safeReturnPath(raw: string | null): string {
  if (!raw) return '/#jobbricks'
  if (raw.startsWith('/#') || raw.startsWith('/')) {
    if (raw.startsWith('//') || raw.startsWith('/\\') || /[\r\n]/.test(raw))
      return '/#jobbricks'
    return raw
  }
  if (raw.startsWith('#') && !/[\r\n]/.test(raw)) return `/${raw}`
  return '/#jobbricks'
}

async function stateSigningKey(secret: string): Promise<CryptoKey> {
  // Domain-separated key derivation so AUTH_COOKIE_SECRET / GOOGLE_CLIENT_SECRET is never used raw.
  const keyMaterial = await crypto.subtle.digest(
    'SHA-256',
    enc.encode(`jobbricks-oauth-state-v1:${secret}`),
  )
  return crypto.subtle.importKey(
    'raw',
    keyMaterial,
    { name: 'HMAC', hash: 'SHA-256' },
    false,
    ['sign', 'verify'],
  )
}

type OAuthStatePayload = {
  state: string
  code_verifier: string
  next: string
  exp: number
}

async function signStateCookie(
  payload: OAuthStatePayload,
  secret: string,
): Promise<string> {
  const payloadB64 = toBase64Url(enc.encode(JSON.stringify(payload)))
  const key = await stateSigningKey(secret)
  const sig = await crypto.subtle.sign('HMAC', key, enc.encode(payloadB64))
  return `${payloadB64}.${toBase64Url(new Uint8Array(sig))}`
}

async function verifyStateCookie(
  cookieVal: string,
  secret: string,
  nowMs: number,
): Promise<OAuthStatePayload | null> {
  const parts = cookieVal.split('.')
  if (parts.length !== 2) return null
  const [payloadB64, sigB64] = parts
  const sigBytes = fromBase64Url(sigB64)
  if (!sigBytes) return null
  const key = await stateSigningKey(secret)
  const valid = await crypto.subtle.verify(
    'HMAC',
    key,
    sigBytes as BufferSource,
    enc.encode(payloadB64),
  )
  if (!valid) return null
  const payloadBytes = fromBase64Url(payloadB64)
  if (!payloadBytes) return null
  try {
    const parsed = JSON.parse(
      dec.decode(payloadBytes),
    ) as Partial<OAuthStatePayload>
    if (
      typeof parsed.state !== 'string' ||
      typeof parsed.code_verifier !== 'string' ||
      typeof parsed.next !== 'string' ||
      typeof parsed.exp !== 'number'
    ) {
      return null
    }
    if (parsed.exp <= Math.floor(nowMs / 1000)) return null
    return parsed as OAuthStatePayload
  } catch {
    return null
  }
}

// Short-lived in-memory JWKS cache per Worker isolate (with automatic refresh on unknown kid).
let jwksCache: { keys: JsonWebKey[]; fetchedAt: number } | null = null
const JWKS_CACHE_MS = 60 * 60 * 1000 // 1 hour

export function clearJwksCacheForTests() {
  jwksCache = null
}

async function fetchGoogleJwks(
  fetchFn: typeof fetch,
  nowMs: number,
  forceRefresh = false,
): Promise<JsonWebKey[]> {
  if (
    !forceRefresh &&
    jwksCache &&
    nowMs - jwksCache.fetchedAt < JWKS_CACHE_MS
  ) {
    return jwksCache.keys
  }
  const res = await fetchFn(GOOGLE_JWKS_URL)
  if (!res.ok) throw new Error(`jwks fetch failed: ${res.status}`)
  const data = (await res.json()) as { keys?: JsonWebKey[] }
  const keys = Array.isArray(data.keys) ? data.keys : []
  jwksCache = { keys, fetchedAt: nowMs }
  return keys
}

export type GoogleIdClaims = {
  iss: string
  aud: string
  sub: string
  email: string
  email_verified: boolean
  name?: string
  picture?: string
  exp: number
}

/**
 * Verifies a Google OpenID Connect ID token using Web Crypto RSASSA-PKCS1-v1_5 + SHA-256
 * against Google's JWKS endpoint, checking iss, aud, exp, and email_verified.
 */
export async function verifyGoogleIdToken(
  idToken: string,
  clientId: string,
  fetchFn: typeof fetch = fetch,
  nowMs: number = Date.now(),
): Promise<GoogleIdClaims | null> {
  const parts = idToken.split('.')
  if (parts.length !== 3) return null
  const [headerB64, payloadB64, sigB64] = parts
  const headerBytes = fromBase64Url(headerB64)
  const payloadBytes = fromBase64Url(payloadB64)
  const sigBytes = fromBase64Url(sigB64)
  if (!headerBytes || !payloadBytes || !sigBytes) return null

  let header: { alg?: string; kid?: string }
  let claims: Partial<GoogleIdClaims>
  try {
    header = JSON.parse(dec.decode(headerBytes))
    claims = JSON.parse(dec.decode(payloadBytes))
  } catch {
    return null
  }
  if (header.alg !== 'RS256' || typeof header.kid !== 'string' || !header.kid) {
    return null
  }

  let keys = await fetchGoogleJwks(fetchFn, nowMs, false)
  let jwk = keys.find(
    (k) => (k as JsonWebKey & { kid?: string }).kid === header.kid,
  )
  if (!jwk) {
    keys = await fetchGoogleJwks(fetchFn, nowMs, true)
    jwk = keys.find(
      (k) => (k as JsonWebKey & { kid?: string }).kid === header.kid,
    )
  }
  if (!jwk) return null

  const cryptoKey = await crypto.subtle.importKey(
    'jwk',
    jwk,
    { name: 'RSASSA-PKCS1-v1_5', hash: 'SHA-256' },
    false,
    ['verify'],
  )
  const sigValid = await crypto.subtle.verify(
    'RSASSA-PKCS1-v1_5',
    cryptoKey,
    sigBytes as BufferSource,
    enc.encode(`${headerB64}.${payloadB64}`),
  )
  if (!sigValid) return null

  const nowSec = Math.floor(nowMs / 1000)
  if (
    claims.iss !== 'https://accounts.google.com' &&
    claims.iss !== 'accounts.google.com'
  ) {
    return null
  }
  if (claims.aud !== clientId) return null
  if (typeof claims.exp !== 'number' || claims.exp <= nowSec - 30) return null
  if (typeof claims.sub !== 'string' || !claims.sub.trim()) return null
  if (typeof claims.email !== 'string' || !claims.email.trim()) return null
  if (claims.email_verified !== true) return null

  return claims as GoogleIdClaims
}

/**
 * Idempotently migrates legacy `records` rows (`review` and `preferences`) to the owner's
 * multi-user tables (`user_job_reviews` and `user_preferences`) using INSERT OR IGNORE.
 */
export async function migrateOwnerRecords(
  db: D1,
  userId: string,
): Promise<{ reviews: number; preferences: number }> {
  let reviews = 0
  let preferences = 0

  const legacyReviews = await db
    .prepare(AUTH_SQL.listLegacyRecords)
    .bind('review')
    .all<{ key: string; value: string; updated_at: string }>()
  for (const row of legacyReviews.results) {
    if (!AD_ID.test(row.key)) continue
    try {
      const parsed = JSON.parse(row.value) as {
        status?: unknown
        note?: unknown
      }
      if (!STATUSES.includes(parsed.status as never)) continue
      const note =
        typeof parsed.note === 'string' ? parsed.note.slice(0, 4000) : ''
      const res = await db
        .prepare(AUTH_SQL.migrateReview)
        .bind(userId, row.key, parsed.status, note, row.updated_at)
        .run()
      if ((res.meta?.changes ?? 0) > 0) reviews++
    } catch {
      // Skip malformed legacy rows without aborting migration.
    }
  }

  const legacyPrefs = await db
    .prepare(AUTH_SQL.listLegacyRecords)
    .bind('preferences')
    .all<{ key: string; value: string; updated_at: string }>()
  const def = legacyPrefs.results.find((r) => r.key === 'default')
  if (def) {
    const res = await db
      .prepare(AUTH_SQL.migratePreferences)
      .bind(userId, def.value, def.updated_at)
      .run()
    if ((res.meta?.changes ?? 0) > 0) preferences++
  }

  return { reviews, preferences }
}

/**
 * Resolves the authenticated actor for `/api/jobs/*` and `/api/auth/me`:
 *  1. Checks same-origin when an `Origin` header is present.
 *  2. Prefers a valid, non-expired D1 session from `__Host-session`.
 *  3. Falls back to legacy `Authorization: Bearer <JOB_ASSIST_TOKEN>` for backwards compatibility.
 */
export async function resolveActor(
  request: Request,
  env: AuthEnv,
  deps: AuthDeps = {},
): Promise<Actor | null> {
  const origin = request.headers.get('Origin')
  if (origin && origin !== new URL(request.url).origin) return null

  const now = (deps.now ?? (() => new Date()))()
  const cookies = parseCookies(request.headers.get('Cookie'))
  const sessionToken = cookies.get(SESSION_COOKIE)
  if (sessionToken && env.JOBS_DB) {
    const sessionHash = await hex(enc.encode(sessionToken))
    const row = await env.JOBS_DB.prepare(AUTH_SQL.getSessionUser)
      .bind(sessionHash)
      .first<AuthUser & { expires_at: string }>()
    if (row && Date.parse(row.expires_at) > now.getTime()) {
      return {
        kind: 'session',
        userId: row.id,
        user: {
          id: row.id,
          email: row.email,
          name: row.name ?? null,
          avatar_url: row.avatar_url ?? null,
        },
      }
    }
    if (row) {
      // Lazily prune expired session rows so stale records do not accumulate in D1.
      await env.JOBS_DB.prepare(AUTH_SQL.deleteSession)
        .bind(sessionHash)
        .run()
        .catch(() => {})
    }
  }

  const bearer = (request.headers.get('Authorization') ?? '').replace(
    /^Bearer\s+/i,
    '',
  )
  if (
    env.JOB_ASSIST_TOKEN &&
    bearer &&
    (await timingSafeStringEqual(bearer, env.JOB_ASSIST_TOKEN))
  ) {
    return {
      kind: 'owner_token',
      userId: env.OWNER_USER_ID?.trim() || null,
    }
  }
  return null
}

function redirectWithCookies(location: string, cookies: string[]): Response {
  const headers = new Headers({
    Location: location,
    'Cache-Control': 'no-store',
    'X-Content-Type-Options': 'nosniff',
    'Referrer-Policy': 'strict-origin-when-cross-origin',
  })
  for (const c of cookies) headers.append('Set-Cookie', c)
  return new Response(null, { status: 302, headers })
}

function jsonWithCookies(
  body: unknown,
  status: number,
  cookies: string[],
): Response {
  const res = reply(body, status)
  const headers = new Headers(res.headers)
  for (const c of cookies) headers.append('Set-Cookie', c)
  return new Response(res.body, { status: res.status, headers })
}

function isSameOriginMutation(request: Request): boolean {
  const origin = request.headers.get('Origin')
  if (origin) return origin === new URL(request.url).origin
  const secFetchSite = request.headers.get('Sec-Fetch-Site')
  if (
    secFetchSite &&
    secFetchSite !== 'same-origin' &&
    secFetchSite !== 'none'
  ) {
    return false
  }
  return true
}

export async function auth(
  request: Request,
  env: AuthEnv,
  deps: AuthDeps = {},
): Promise<Response> {
  const url = new URL(request.url)
  const path = url.pathname
  const now = (deps.now ?? (() => new Date()))()
  const fetchFn = deps.fetch ?? fetch

  if (path === '/api/auth/me') {
    if (request.method !== 'GET') return reply({ error: 'GET only' }, 405)
    const actor = await resolveActor(request, env, deps)
    return reply({ user: actor?.kind === 'session' ? actor.user : null })
  }

  if (path === '/api/auth/logout') {
    if (request.method !== 'POST') return reply({ error: 'POST only' }, 405)
    if (!isSameOriginMutation(request)) {
      return reply({ error: 'forbidden origin' }, 403)
    }
    const cookies = parseCookies(request.headers.get('Cookie'))
    const sessionToken = cookies.get(SESSION_COOKIE)
    if (sessionToken && env.JOBS_DB) {
      const sessionHash = await hex(enc.encode(sessionToken))
      await env.JOBS_DB.prepare(AUTH_SQL.deleteSession).bind(sessionHash).run()
    }
    return jsonWithCookies({ ok: true }, 200, [
      formatCookie(SESSION_COOKIE, '', 0),
    ])
  }

  if (path === '/api/auth/account') {
    if (request.method !== 'DELETE') return reply({ error: 'DELETE only' }, 405)
    if (!isSameOriginMutation(request)) {
      return reply({ error: 'forbidden origin' }, 403)
    }
    const actor = await resolveActor(request, env, deps)
    if (!actor || actor.kind !== 'session') {
      return reply({ error: 'session required' }, 401)
    }
    if (!env.JOBS_DB) {
      return reply({ error: 'storage is not configured' }, 503)
    }
    await env.JOBS_DB.prepare(AUTH_SQL.deleteUser).bind(actor.userId).run()
    return jsonWithCookies({ deleted: true }, 200, [
      formatCookie(SESSION_COOKIE, '', 0),
    ])
  }

  if (path === '/api/auth/google/login') {
    if (request.method !== 'GET') return reply({ error: 'GET only' }, 405)
    const clientId = env.GOOGLE_CLIENT_ID?.trim()
    const secret = (env.AUTH_COOKIE_SECRET ?? env.GOOGLE_CLIENT_SECRET)?.trim()
    if (
      !clientId ||
      !env.GOOGLE_CLIENT_SECRET?.trim() ||
      !secret ||
      !env.JOBS_DB
    ) {
      return reply({ error: 'google auth is not configured' }, 503)
    }
    const state = randomToken(32)
    const codeVerifier = randomToken(32)
    const codeChallenge = await sha256Base64Url(codeVerifier)
    const next = safeReturnPath(url.searchParams.get('next'))
    const exp = Math.floor(now.getTime() / 1000) + OAUTH_STATE_TTL_SECONDS
    const signedCookie = await signStateCookie(
      { state, code_verifier: codeVerifier, next, exp },
      secret,
    )

    const googleUrl = new URL(GOOGLE_AUTH_URL)
    googleUrl.searchParams.set('client_id', clientId)
    googleUrl.searchParams.set(
      'redirect_uri',
      `${url.origin}/api/auth/google/callback`,
    )
    googleUrl.searchParams.set('response_type', 'code')
    googleUrl.searchParams.set('scope', 'openid email profile')
    googleUrl.searchParams.set('state', state)
    googleUrl.searchParams.set('code_challenge', codeChallenge)
    googleUrl.searchParams.set('code_challenge_method', 'S256')
    googleUrl.searchParams.set('prompt', 'select_account')

    return redirectWithCookies(googleUrl.toString(), [
      formatCookie(OAUTH_STATE_COOKIE, signedCookie, OAUTH_STATE_TTL_SECONDS),
    ])
  }

  if (path === '/api/auth/google/callback') {
    if (request.method !== 'GET') return reply({ error: 'GET only' }, 405)
    const clearState = formatCookie(OAUTH_STATE_COOKIE, '', 0)
    const clientId = env.GOOGLE_CLIENT_ID?.trim()
    const clientSecret = env.GOOGLE_CLIENT_SECRET?.trim()
    const cookieSecret = (env.AUTH_COOKIE_SECRET ?? clientSecret)?.trim()
    if (!clientId || !clientSecret || !cookieSecret || !env.JOBS_DB) {
      return jsonWithCookies({ error: 'google auth is not configured' }, 503, [
        clearState,
      ])
    }

    if (url.searchParams.get('error')) {
      return redirectWithCookies('/#jobbricks?auth=cancelled', [clearState])
    }

    const code = url.searchParams.get('code')
    const state = url.searchParams.get('state')
    const cookies = parseCookies(request.headers.get('Cookie'))
    const rawStateCookie = cookies.get(OAUTH_STATE_COOKIE)
    if (!code || !state || !rawStateCookie) {
      return jsonWithCookies({ error: 'invalid oauth state' }, 400, [
        clearState,
      ])
    }

    const verifiedState = await verifyStateCookie(
      rawStateCookie,
      cookieSecret,
      now.getTime(),
    )
    if (
      !verifiedState ||
      !(await timingSafeStringEqual(verifiedState.state, state))
    ) {
      return jsonWithCookies({ error: 'invalid oauth state' }, 400, [
        clearState,
      ])
    }

    const tokenBody = new URLSearchParams({
      code,
      client_id: clientId,
      client_secret: clientSecret,
      redirect_uri: `${url.origin}/api/auth/google/callback`,
      grant_type: 'authorization_code',
      code_verifier: verifiedState.code_verifier,
    })
    const tokenRes = await fetchFn(GOOGLE_TOKEN_URL, {
      method: 'POST',
      headers: { 'Content-Type': 'application/x-www-form-urlencoded' },
      body: tokenBody.toString(),
    })
    if (!tokenRes.ok) {
      return jsonWithCookies({ error: 'token exchange failed' }, 502, [
        clearState,
      ])
    }
    const tokenJson = (await tokenRes.json()) as { id_token?: string }
    if (!tokenJson.id_token) {
      return jsonWithCookies({ error: 'missing id_token' }, 502, [clearState])
    }

    let claims: GoogleIdClaims | null = null
    try {
      claims = await verifyGoogleIdToken(
        tokenJson.id_token,
        clientId,
        fetchFn,
        now.getTime(),
      )
    } catch {
      return jsonWithCookies({ error: 'id_token verification failed' }, 502, [
        clearState,
      ])
    }
    if (!claims) {
      return jsonWithCookies({ error: 'invalid id_token' }, 401, [clearState])
    }

    const userId = `google:${claims.sub}`
    const nowIso = now.toISOString()
    await env.JOBS_DB.prepare(AUTH_SQL.upsertUser)
      .bind(
        userId,
        claims.email,
        claims.name ?? null,
        claims.picture ?? null,
        nowIso,
        nowIso,
      )
      .run()

    if (
      env.OWNER_GOOGLE_EMAIL &&
      claims.email.toLowerCase() === env.OWNER_GOOGLE_EMAIL.trim().toLowerCase()
    ) {
      await migrateOwnerRecords(env.JOBS_DB, userId)
    }

    const sessionToken = randomToken(32)
    const sessionHash = await hex(enc.encode(sessionToken))
    const expiresAt = new Date(
      now.getTime() + SESSION_TTL_SECONDS * 1000,
    ).toISOString()
    await env.JOBS_DB.prepare(AUTH_SQL.insertSession)
      .bind(sessionHash, userId, expiresAt, nowIso)
      .run()

    return redirectWithCookies(verifiedState.next, [
      clearState,
      formatCookie(SESSION_COOKIE, sessionToken, SESSION_TTL_SECONDS),
    ])
  }

  return reply({ error: 'not found' }, 404)
}
