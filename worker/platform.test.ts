import { test } from 'node:test'
import assert from 'node:assert/strict'
import worker, { type Env } from './index.ts'

const path = '/api/platform/diagnostics'
function fixture(id = 'google:123', expires_at = '2100-01-01T00:00:00Z') {
  const reads: string[] = []
  const env: Env = {
    ASSETS: { fetch: async () => new Response(null, { status: 404 }) },
    RATE_LIMITER: { limit: async () => ({ success: true }) },
    OWNER_USER_ID: 'google:123',
    JOB_ASSIST_TOKEN: 'legacy',
    JOBS_DB: {
      prepare: () => ({
        bind: () => ({
          first: async <T>() => ({ id, expires_at }) as T,
          all: async () => ({ results: [] }),
          run: async () => ({}),
        }),
      }),
    },
    PLATFORM_DIAGNOSTICS: {
      get: async (key) => {
        reads.push(key)
        return {
          size: 500,
          json: async () => ({
            schema: 1,
            run: '42',
            at: '2026-01-01T00:00:00Z',
            generated_at: '2026-01-01T00:00:00Z',
            private: 'excluded',
            rows: {
              123: {
                contacts_removed: 2,
                text: 'excluded',
                events: [
                  ['closed', '2026-01-01'],
                  ['https://excluded', 'secret'],
                ],
              },
            },
          }),
        }
      },
    },
  }
  const get = (
    url = path,
    headers: Record<string, string> = { Cookie: '__Host-session=value' },
    method = 'GET',
  ) =>
    worker.fetch(
      new Request('https://site.test' + url, { headers, method }),
      env,
    )
  return { reads, get, env }
}
test('only a current Google owner session can read diagnostics', async () => {
  const { get, reads, env } = fixture()
  assert.equal((await get(path, {})).status, 401)
  assert.equal(
    (await get(path, { Authorization: 'Bearer legacy' })).status,
    401,
  )
  for (const expires of ['2000-01-01T00:00:00Z', 'invalid']) {
    const expired = fixture(undefined, expires)
    assert.equal((await expired.get()).status, 401)
    assert.deepEqual(expired.reads, [])
  }
  const other = fixture('google:456')
  assert.equal((await other.get()).status, 403)
  assert.deepEqual(other.reads, [])
  env.OWNER_USER_ID = undefined
  assert.equal((await get()).status, 403)
  assert.deepEqual(reads, [])
})
test('rejects invalid paths, origins, verbs, parameters and missing rate limits before storage', async () => {
  const { get, reads, env } = fixture()
  for (const suffix of ['?key=raw', '?id=abc', '?id=../', '?id=1&id=2', '?id='])
    assert.equal((await get(path + suffix)).status, 400)
  assert.equal((await get(path + '/records')).status, 404)
  assert.equal((await get(path, undefined, 'POST')).status, 405)
  assert.equal(
    (await get(path, { 'Sec-Fetch-Site': 'cross-site' })).status,
    403,
  )
  env.RATE_LIMITER = undefined
  assert.equal((await get()).status, 503)
  assert.deepEqual(reads, [])
})
test('owner gets only selected fields from fixed objects, uncached', async () => {
  const { get, reads, env } = fixture()
  const result = await get(path + '?id=123')
  assert.equal(result.status, 200)
  assert.match(result.headers.get('Cache-Control')!, /no-store/)
  const body = await result.text()
  assert.doesNotMatch(body, /excluded/)
  assert.equal(JSON.parse(body).contacts_removed, 2)
  const report = await get()
  assert.equal(report.status, 200)
  assert.doesNotMatch(await report.text(), /excluded/)
  assert.deepEqual(
    reads,
    ['records', 'job_assistant', 'job_enrichment'].map(
      (n) => 'control/v1/' + n + '.json',
    ),
  )
  assert.equal((await get(path + '?id=5')).status, 404)
  env.PLATFORM_DIAGNOSTICS = undefined
  assert.equal((await get()).status, 503)
})
