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
  await page
    .locator('.ja-ad-secondary details.ja-fold summary', {
      hasText: /Employment details/i,
    })
    .click()
  await page.getByRole('link', { name: 'How was this job processed?' }).click()
  await expect(page).toHaveURL(/#platform\?view=inspect&id=1000/)
  await page.reload()
  await expect(
    page.getByRole('heading', { name: 'Data Engineer 1', exact: true }),
  ).toBeVisible()
})

test('discovery tab renders employer funnel, method comparison, filters and inspector @mobile', async ({
  page,
}) => {
  const rel = 'a'.repeat(64)
  await page.route('**/data/delivery.json', (r) =>
    r.fulfill({
      json: {
        manifest_url: 'https://data.antonernstsson.com/manifests/current.json',
      },
    }),
  )
  await page.route('**/manifests/current.json*', (r) =>
    r.fulfill({
      json: {
        schema_version: 2,
        snapshot: rel,
        activated_at: at,
        groups: {
          'job-assistant': {
            release: rel,
            published_at: at,
            key: `releases/job-assistant/${rel}/manifest.json`,
            sha256: '0'.repeat(64),
            bytes: 10,
            dependencies: {},
          },
        },
        routes: [],
      },
    }),
  )
  await page.route('**/status/platform-catalog.json*', (r) =>
    r.fulfill({
      json: {
        ...catalog,
        release: rel,
        coverage: {
          open_jobs: 120,
          sources: [
            {
              name: 'platsbanken',
              jobs: 80,
              exclusive: 60,
              first_finder_share: 0.7,
              median_latency_hours: 1.5,
              quality: 0.95,
              share_of_open: 0.67,
            },
          ],
          ats: {
            monitored: 10,
            ok: 9,
            failed: 1,
            active: 8,
            empty: 1,
            jobs: 40,
            it_jobs: 30,
          },
          enrichment: {
            employers: 100,
            with_scb: 80,
            with_domain: 40,
            with_ats: 10,
            with_reports: 35,
            with_ted: 12,
          },
        },
      },
    }),
  )
  await page.route('**/status/platform/demo/intelligence.json*', (r) =>
    r.fulfill({
      json: {
        schema: 1,
        dataset: 'demo',
        reconciliation: {
          summary: {
            dim_job_open_it: 120,
            dim_platsbanken_open_it: 80,
            dim_external_only_open_it: 40,
            platsbanken_store_open_non_dup: 80,
            platsbanken_same_source_canonical_merges: 0,
            platsbanken_open_exact_duplicates: 0,
          },
          sources: [],
        },
        source_intelligence: {
          catalog: [],
          overlap_matrix: [],
          windows: {},
          discovery_funnel: {
            availability: 'available',
            provider: 'tavily',
            day: '2026-12-18',
            queries_last_run: 8,
            used_month: 54,
            monthly_cap: 400,
            remaining_budget: 346,
            total_candidates: 24,
            detected_boards: 6,
            net_new_boards: 4,
            verified_boards: 4,
            active_boards: 3,
            canonical_open_it_jobs: 12,
            exclusive_open_it_jobs: 9,
          },
        },
        employer_coverage: {
          summary: {
            total_registered: 100,
            verified_org_number: 90,
            unresolved_name_only: 10,
            corporate_eligible: 70,
            public_sector: 20,
            with_scb: 80,
            with_sni: 80,
            with_domain: 40,
            with_ats_board: 10,
            with_active_jobs: 30,
            with_historical_jobs: 50,
            with_annual_reports: 35,
            corporate_annual_report_pct: 50,
            with_ted_contracts: 12,
          },
          by_sector: [],
          opportunities: [],
        },
        ats_health: { categories: {}, providers: [], boards: [] },
        annual_reports: {
          progress: {
            processed_archives: 10,
            remaining_archives: 20,
            latest_available: null,
            latest_committed: null,
            files_read_last_run: 5,
            bytes_received_last_run: 1000,
            duration_seconds: 12,
            estimated_runs_remaining: 4,
            newly_followed_unscanned: 0,
            matched_organisations: 35,
            status: 'ok',
          },
          years: [],
          employer_matrix: [],
        },
        quality_diagnostics: [],
        discovery: {
          availability: 'available',
          day: '2026-12-18',
          overview: {
            total_employers: 90,
            intermediaries: 8,
            with_domain: 40,
            with_high_confidence_domain: 32,
            with_ats_detected: 12,
            with_ats_verified: 10,
            with_ats_active: 8,
            ready_for_career_probe: 28,
            needs_web_discovery: 42,
            shared_portals_rejected: 5,
          },
          funnel: [
            {
              stage: 'registered_legal_employers',
              label: 'Registered legal employers',
              count: 90,
              pct: 100,
            },
            {
              stage: 'official_domain',
              label: 'Official company domain',
              count: 40,
              pct: 44.4,
            },
          ],
          methods: [
            { method: 'homepage_link', count: 7 },
            { method: 'sitemap', count: 3 },
          ],
          employers: [
            {
              org_number: '5560360793',
              name: 'Nordic Cloud AB',
              hq_city: 'Stockholm',
              domain: 'nordiccloud.se',
              domain_confidence: 'high_confidence',
              domain_source: 'job_links_employer_url',
              ats_board: 'greenhouse/nordiccloud',
              ats_system: 'greenhouse',
              discovery_method: 'homepage_link',
              lifecycle_state: 'active',
              health_state: 'active',
              failure_category: null,
              is_intermediary: false,
              is_public_sector: false,
              open_ads: 6,
              historical_ads: 24,
              ted_awards: 2,
              priority_score: 74.2,
              priority_tier: 'high',
              priority_reasons: ['active_hiring:6_open_ads'],
              next_step: 'monitor_active_board',
              last_checked_at: '2026-12-18',
            },
          ],
        },
      },
    }),
  )
  await page.goto('/#platform?view=coverage&tab=discovery')
  await expect(
    page.getByRole('heading', {
      name: 'Autonomous employer discovery overview',
    }),
  ).toBeVisible()
  await expect(page.getByText('homepage_link')).toBeVisible()
  await page.getByLabel('Search discovery queue').fill('nordiccloud')
  await page.getByRole('cell', { name: 'Nordic Cloud AB' }).click()
  const dialog = page.getByRole('dialog', { name: 'Nordic Cloud AB' })
  await expect(dialog.getByText('active_hiring:6_open_ads')).toBeVisible()
  await expect(dialog.getByText('greenhouse/nordiccloud')).toBeVisible()
})

test('sources view separates health, freshness, execution outcome and explains cached/partial reasons @mobile', async ({
  page,
}) => {
  const rel = 'b'.repeat(64)
  await page.route('**/data/delivery.json', (r) =>
    r.fulfill({
      json: {
        manifest_url: 'https://data.antonernstsson.com/manifests/current.json',
      },
    }),
  )
  await page.route('**/manifests/current.json*', (r) =>
    r.fulfill({
      json: {
        schema_version: 2,
        snapshot: rel,
        activated_at: at,
        groups: {
          'job-assistant': {
            release: rel,
            published_at: at,
            key: `releases/job-assistant/${rel}/manifest.json`,
            sha256: '0'.repeat(64),
            bytes: 10,
            dependencies: {},
          },
        },
        routes: [],
      },
    }),
  )
  await page.route('**/status/platform-catalog.json*', (r) =>
    r.fulfill({
      json: {
        ...catalog,
        release: rel,
        coverage: {
          open_jobs: 120,
          sources: [],
          ats: {
            monitored: 906,
            verified: 852,
            failed: 54,
            empty: 50,
            active: 802,
          },
        },
      },
    }),
  )
  await page.route('**/status/platform/demo/intelligence.json*', (r) =>
    r.fulfill({
      json: {
        schema: 1,
        dataset: 'demo',
        reconciliation: {
          summary: {
            dim_job_open_it: 120,
            dim_platsbanken_open_it: 80,
            dim_external_only_open_it: 40,
            platsbanken_store_open_non_dup: 80,
            platsbanken_same_source_canonical_merges: 0,
            platsbanken_open_exact_duplicates: 0,
          },
          sources: [],
        },
        source_intelligence: {
          catalog: [],
          overlap_matrix: [],
          windows: {},
          discovery_funnel: {
            availability: 'available',
            provider: 'tavily',
            day: '2026-12-19',
            queries_last_run: 0,
            used_month: 54,
            monthly_cap: 400,
            remaining_budget: 346,
            total_candidates: 24,
            detected_boards: 6,
            verified_boards: 4,
            active_boards: 3,
            canonical_open_it_jobs: 12,
            exclusive_open_it_jobs: 9,
          },
        },
        employer_coverage: {
          summary: {
            total_registered: 100,
            verified_org_number: 90,
            unresolved_name_only: 10,
            corporate_eligible: 70,
            public_sector: 20,
            with_scb: 80,
            with_sni: 80,
            with_domain: 40,
            with_ats_board: 10,
            with_active_jobs: 30,
            with_historical_jobs: 50,
            with_annual_reports: 35,
            corporate_annual_report_pct: 50,
            with_ted_contracts: 12,
          },
          by_sector: [],
          opportunities: [],
        },
        ats_health: {
          categories: { active: 802, empty: 50, network_or_parse_error: 17 },
          completeness: { complete: 836, likely_truncated_100: 16 },
          providers: [],
          boards: [],
        },
        annual_reports: {
          progress: {
            processed_archives: 706,
            remaining_archives: 404,
            latest_available: null,
            latest_committed: null,
            files_read_last_run: 3,
            bytes_received_last_run: 1000,
            duration_seconds: 12,
            estimated_runs_remaining: 135,
            newly_followed_unscanned: 0,
            matched_organisations: 3059,
            status: 'partial_success',
          },
          years: [],
          employer_matrix: [],
        },
        quality_diagnostics: [],
        source_health: {
          job_search: {
            role: 'reconciliation',
            execution_outcome: 'cached',
            health: 'healthy',
            freshness: 'fresh',
            cadence_hours: 24,
            last_collection_at: '2026-12-19T05:01:00Z',
            last_full_success_at: '2026-12-19T05:01:00Z',
            reason_code: 'already_reconciled_today',
            completeness: null,
          },
          job_ats: {
            role: 'ad_source',
            execution_outcome: 'partial_success',
            health: 'attention_required',
            freshness: 'fresh',
            cadence_hours: 24,
            last_collection_at: '2026-12-19T05:54:00Z',
            last_full_success_at: null,
            reason_code: 'partial_board_failures',
            completeness: {
              current: 852,
              total: 906,
              unit: 'boards',
              pct: 94.0,
              status: 'partial',
              truncated_boards: 16,
            },
          },
        },
      },
    }),
  )
  await page.goto('/#platform?view=sources')
  await expect(page.getByText('Reconciles Platsbanken')).toBeVisible()
  await page.getByRole('button', { name: /JobSearch/ }).click()
  const jsDialog = page.getByRole('dialog', { name: 'JobSearch' })
  await expect(
    jsDialog.getByText(/Daily reconciliation completed/),
  ).toBeVisible()
  await jsDialog.getByRole('button', { name: /Close/ }).click()

  await page.getByRole('button', { name: /ATS ↗/ }).click()
  const atsDialog = page.getByRole('dialog', { name: 'ATS' })
  await expect(atsDialog.getByText(/852 of 906 boards verified/)).toBeVisible()
  await atsDialog
    .getByRole('button', { name: /network_or_parse_error: 17/ })
    .click()
  await expect(page).toHaveURL(
    /view=coverage.*tab=ats.*atsCat=network_or_parse_error/,
  )
})
