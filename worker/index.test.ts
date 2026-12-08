/**
 * The Worker with env.ASSETS and the rate limiter mocked: static files, the app shell for page
 * addresses, 404 for unknown API routes and the limiter in front of /api/jobs/*.
 */
import { test } from 'node:test'
import assert from 'node:assert/strict'
import worker, { type Env } from './index.ts'

function env(allowed = true): Env {
  return {
    RATE_LIMITER: { limit: async () => ({ success: allowed }) },
    ASSETS: {
      fetch: async (r) => {
        const path = new URL(r.url).pathname
        return new Response(`asset ${path}`, {
          status: path === '/' ? 200 : 404,
        })
      },
    },
  }
}

test('assets pass through untouched', async () => {
  const r = await worker.fetch(new Request('https://site.test/'), env())
  assert.equal(await r.text(), 'asset /')
})

test('page addresses get the app shell; missing files and data 404', async () => {
  const e = env()
  const get = (path: string) =>
    worker.fetch(new Request(`https://site.test${path}`), e)
  const page = await get('/jobs')
  assert.equal(page.status, 200)
  assert.equal(await page.text(), 'asset /')
  for (const path of [
    '/data/missing.json',
    '/data/dir',
    '/assets/gone.js',
    '/x.png',
  ]) {
    const r = await get(path)
    assert.equal(r.status, 404, path)
    assert.equal(await r.text(), `asset ${path}`)
  }
})

test('unknown API routes 404, including the removed Allegora endpoints', async () => {
  for (const path of ['/api/nothing', '/api/answer', '/api/embed']) {
    const r = await worker.fetch(
      new Request(`https://site.test${path}`, { method: 'POST' }),
      env(),
    )
    assert.equal(r.status, 404, path)
  }
})

test('job records fail closed without the limiter and answer 429 when it refuses', async () => {
  const url = 'https://site.test/api/jobs/records'
  const none = { ...env(), RATE_LIMITER: undefined }
  assert.equal((await worker.fetch(new Request(url), none)).status, 503)
  assert.equal((await worker.fetch(new Request(url), env(false))).status, 429)
})
