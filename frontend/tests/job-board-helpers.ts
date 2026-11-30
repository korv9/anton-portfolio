/** Shared set-up of the #jobs specs: the fixture files and /api/jobs/ mocked at the network. */
import type { Page } from '@playwright/test'
import { expect } from './test'
import { jobAssistantFixture } from './fixtures/job-assistant'
import { jobMarketFixture } from './fixtures/job-market'

export const shots = process.env.JOBS_SCREENSHOTS

export type Fixture = ReturnType<typeof jobAssistantFixture>

export type Options = {
  /** Released files answered with this HTTP status instead of the fixture. */
  fail?: Partial<
    Record<'ads' | 'matches' | 'texts' | 'demand' | 'texts-remaining', number>
  >
  /**
   * The market tab's files (jobs/*.json and job-assistant/time-to-close.json): the synthetic
   * fixture by default, a status per file name to fail it, or 'served' to leave jobs/ to the
   * dev server (real archive copies placed in public/data/jobs for screenshots).
   */
  market?: 'served' | Record<string, number>
  /** Every /api/jobs/ route answers with this status (503: storage not configured). */
  api?: number
  /** Requests for texts-remaining.json. */
  remaining?: string[]
  /** The review PUTs that reached the mock, with their bodies. */
  puts?: { id: string; body: unknown }[]
}

export async function board(
  page: Page,
  hash = '#jobs',
  f: Fixture = jobAssistantFixture(),
  o: Options = {},
) {
  // The committed delivery reads job-assistant/ from R2; these fixtures stand in for it locally.
  await page.route('**/data/delivery.json', async (route) => {
    const { live: _, ...local } = await (await route.fetch()).json()
    return route.fulfill({ json: local })
  })
  const market: Record<string, unknown> = jobMarketFixture()
  const marketStatus = typeof o.market === 'object' ? o.market : {}
  await page.route('**/data/job-assistant/*.json', (route) => {
    const name = new URL(route.request().url()).pathname.split('/').pop()!
    const key = name.replace('.json', '')
    const failed = o.fail?.[key as 'ads'] ?? marketStatus[key]
    if (failed) return route.fulfill({ status: failed, body: 'down' })
    if (name === 'texts-remaining.json') o.remaining?.push(name)
    return route.fulfill({
      json:
        key in f ? f[key as 'ads' | 'status' | 'texts-remaining'] : market[key],
    })
  })
  if (o.market !== 'served')
    await page.route('**/data/jobs/*.json', (route) => {
      const key = new URL(route.request().url()).pathname
        .split('/')
        .pop()!
        .replace('.json', '')
      if (!(key in market)) return route.fallback()
      if (marketStatus[key])
        return route.fulfill({ status: marketStatus[key], body: 'down' })
      return route.fulfill({ json: market[key] })
    })
  await page.route('**/api/jobs/**', (route) => {
    const request = route.request()
    const what = new URL(request.url()).pathname.split('/').pop()
    if (o.api)
      return route.fulfill({
        status: o.api,
        json: { error: 'job assistant storage is not configured' },
      })
    // Public: the approved profile only, as worker/jobs.ts answers without the token.
    if (what === 'profile') return route.fulfill({ json: f.profile })
    // Like worker/jobs.ts: statuses only with the owner token.
    if (!route.request().headers()['authorization'])
      return route.fulfill({
        status: 401,
        json: { error: 'owner token required' },
      })
    if (what === 'reviews') return route.fulfill({ json: f.reviews })
    if (request.method() === 'PUT' && request.url().includes('/reviews/')) {
      o.puts?.push({ id: what!, body: request.postDataJSON() })
      return route.fulfill({ json: { updated_at: new Date().toISOString() } })
    }
    return route.fulfill({ status: 404, json: { error: 'not found' } })
  })
  await page.goto('/' + hash)
  if (!hash.includes('tab=') && !o.fail?.ads)
    await expect(page.locator('a.ja-item').first()).toBeVisible()
}
export const asOwner = (page: Page) =>
  page.addInitScript(() =>
    localStorage.setItem('job-assistant-owner-token', 'fixture-token'),
  )
/** The count on a list tab, e.g. tab(page, 'Saved'). */
export const tab = (page: Page, name: string) =>
  page.getByRole('button', { name: new RegExp(`^${name} `) })
