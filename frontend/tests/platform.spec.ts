import { test, expect } from './test'
import { board } from './job-board-helpers'
import type { Catalog, Detail, Run, Table } from '../src/platform/model'

const at = '2026-03-01T10:00:00Z'
const raw: Table = {
  name: 'raw_ads',
  layer: 'bronze',
  schema: 'demo',
  materialization: 'table',
  description: 'Incoming ads',
  path: '',
  rows: 2,
  updated_at: at,
  upstream: [],
  sources: ['job_assistant'],
  columns: [
    {
      name: 'job_id',
      type: 'VARCHAR',
      nullable: false,
      description: 'Job identifier',
      key: true,
    },
  ],
}
const catalog: Catalog = {
  version: 1,
  dataset: 'demo',
  generated_at: at,
  release: null,
  coverage: null,
  history: [
    {
      at: '2026-02-28T10:00:00Z',
      release: 'previous',
      coverage: null,
      rows: { open_ads: 4 },
      changes: [['open_ads', 'city', 'INTEGER', 'VARCHAR']],
      test_counts: { open_ads: { warn: 2 } },
      null_rates: { open_ads: { city: 0.25 } },
    },
    {
      at: '2026-02-27T10:00:00Z',
      release: 'legacy',
      coverage: null,
      rows: { open_ads: 3 },
      changes: [],
      null_rates: {},
    },
  ],
  tables: [
    raw,
    {
      ...raw,
      name: 'open_ads',
      layer: 'gold',
      upstream: [raw.name],
      columns: [
        ...raw.columns,
        {
          name: 'city',
          type: 'VARCHAR',
          nullable: true,
          description: 'Job location',
          key: false,
        },
      ],
    },
  ],
  tests: [
    {
      name: 'not_null_city',
      table: 'open_ads',
      column: 'city',
      status: 'fail',
      severity: 'error',
      failures: 1,
      at,
      description: 'Missing city',
    },
  ],
}
const detail: Detail = {
  dataset: 'demo',
  profiles: {
    city: { nulls: 1, distinct: 1, frequencies: [{ value: 'Lund', count: 1 }] },
  },
  profile_rows: 2,
  sample: [
    { job_id: '1000', city: null },
    { job_id: '1001', city: 'Lund' },
  ],
  method: 'open_first',
}
const timing = {
  started_at: at,
  completed_at: '2026-03-01T10:00:12Z',
  duration_seconds: 12,
  status: 'failure',
}
const run: Run = {
  ...timing,
  id: '42',
  attempt: 2,
  workflow: 'Collect jobs',
  trigger: 'schedule',
  sha: 'abcdef012345',
  stages: [{ ...timing, step: 'Fetch ads', source: 'job_assistant' }],
  metrics: {},
  tests: {},
  failures: [],
}

test.beforeEach(async ({ page }) => {
  const files: Record<string, unknown> = {
    'platform-catalog.json': catalog,
    'platform/demo/details/open_ads.json': detail,
    'platform/demo/evidence.json': { schema: 1, rows: [] },
    'platform-runs.json': { version: 1, runs: [run] },
    'ingestion.json': { subjects: {} },
  }
  await page.route('**/status/**', (route) => {
    const key = new URL(route.request().url()).pathname.split('/status/')[1]
    return key in files
      ? route.fulfill({ json: files[key] })
      : route.fulfill({ status: 404 })
  })
  await page.route('**/data/delivery.json', (route) =>
    route.fulfill({ status: 404 }),
  )
  await page.route('**/data/job-assistant/status.json', (route) =>
    route.fulfill({ json: { fetched_until: at } }),
  )
  await page.route('**/api/**', (route) =>
    route.fulfill({ status: 401, json: {} }),
  )
})

test('home opens the workspace and catalog filters narrow models @mobile', async ({
  page,
  isMobile,
}) => {
  await page.goto('/')
  await page
    .locator('a[href="#platform"]')
    .filter({ hasText: 'Data Platform' })
    .first()
    .click()
  await expect(
    page.getByRole('heading', { name: 'Explore the data behind jobBricks' }),
  ).toBeVisible()
  const browse = page.getByRole('button', { name: 'Browse', exact: true })
  if (isMobile) await browse.click()
  const rail = page.getByRole('complementary', { name: 'Data Platform' })
  await rail.getByRole('button', { name: 'Catalog' }).click()
  const main = page.locator('.dp-main')
  await expect(main.getByRole('row')).toHaveCount(3)
  if (isMobile) await browse.click()
  await rail.getByText(/^Filters/).click()
  await rail.getByLabel('All layers').selectOption('bronze')
  await rail.getByLabel('Search tables and columns').fill('city')
  await expect(rail.getByText('No matching models')).toBeVisible()
  await rail.getByLabel('All layers').selectOption('gold')
  await rail.getByLabel('All test results').selectOption('fail')
  await rail.getByRole('button', { name: 'open_ads' }).click()
  await expect(main.getByRole('heading', { name: 'open_ads' })).toBeVisible()
  await main.getByRole('button', { name: 'raw_ads' }).click()
  await expect(main.getByRole('heading', { name: 'raw_ads' })).toBeVisible()
})

test('column profile leads to the matching NULL sample and row details @mobile', async ({
  page,
}) => {
  await page.goto('/#platform?view=catalog&table=open_ads')
  await page.getByRole('button', { name: 'Schema', exact: true }).click()
  await page.getByRole('button', { name: 'city', exact: true }).click()
  const column = page.getByRole('dialog', { name: 'city' })
  await expect(column.getByText('Lund')).toBeVisible()
  await column.getByRole('button', { name: /Find NULL/ }).click()
  await expect(page.getByLabel('Search sample')).toHaveValue('NULL')
  await expect(page.getByLabel('Visible columns')).toHaveValue('city')
  await expect(page.getByRole('row')).toHaveCount(2)
  await page.getByRole('cell', { name: '1000' }).click()
  await expect(
    page.getByRole('dialog', { name: 'open_ads' }).locator('pre'),
  ).toContainText('"city": null')
})

test('history separates previous test outcomes and sampled NULL rates @mobile', async ({
  page,
}) => {
  await page.goto('/#platform?view=catalog&table=open_ads&tab=history')
  await expect(page.getByText('city · INTEGER → VARCHAR')).toBeVisible()
  await expect(
    page.locator('dl div').filter({ hasText: 'warn' }).locator('dd'),
  ).toHaveText('2')
  await expect(
    page.getByText('No verified data available for this view.'),
  ).toBeVisible()
  await page.getByText('Profile NULL rates').click()
  await expect(page.getByText('25.00%')).toBeVisible()
})

test('failed stage links to its source and downstream models @mobile', async ({
  page,
}) => {
  await page.goto('/#platform?view=runs')
  await page.getByRole('button', { name: /42\.2/ }).click()
  await page.getByRole('button', { name: /Fetch ads.*failure/i }).click()
  await page.getByRole('button', { name: /Source details/ }).click()
  const source = page.getByRole('dialog', { name: 'JobStream' })
  await expect(
    source.getByRole('button', { name: /Inspect run 42/ }),
  ).toBeVisible()
  await source.getByRole('button', { name: 'open_ads' }).click()
  await expect(page.getByRole('heading', { name: 'open_ads' })).toBeVisible()
})

test('an ad opens its record inspector and survives reload', async ({
  page,
}) => {
  await board(page, '#jobbricks?place=sverige&ad=1000')
  await page.getByRole('link', { name: 'How was this job processed?' }).click()
  await expect(page).toHaveURL(/#platform\?view=inspect&id=1000/)
  await page.reload()
  await expect(
    page.getByRole('heading', { name: 'Data Engineer 1', exact: true }),
  ).toBeVisible()
})
