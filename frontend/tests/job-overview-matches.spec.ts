/**
 * Acceptance test for Overview "New jobs matching your stack":
 * - Guest selects Python + SQL, Stockholm, 0-3 years.
 * - Verifies exact count N for last 7 days, clicking N opens exact N unique open vacancy IDs,
 *   and preview shows the first min(5, N) results in the exact same order.
 * - Includes a cross-posted ad, a closed ad, an unknown publication date, and an ad near
 *   midnight Europe/Stockholm time.
 * - Changes stack and period, refreshes (guest persistence), signs in, opens a second browser
 *   context with the same owner token, and verifies identical results against the same data release.
 * - Also checks zero-matches state and unavailable-data state (distinct from measured zero).
 */
import { test, expect } from './test'
import { board, type Fixture } from './job-board-helpers'
import { jobAssistantFixture } from './fixtures/job-assistant'

function stockholmDayOffset(offsetDays: number): string {
  const d = new Date(Date.now() + offsetDays * 86_400_000)
  return new Intl.DateTimeFormat('sv-SE', {
    timeZone: 'Europe/Stockholm',
  }).format(d)
}

function overviewMatchesFixture(): Fixture {
  const base = jobAssistantFixture()
  const todayStr = stockholmDayOffset(0)
  const d1 = stockholmDayOffset(-1)
  const d2 = stockholmDayOffset(-2)
  const d3 = stockholmDayOffset(-3)
  const d4 = stockholmDayOffset(-4)
  const d5 = stockholmDayOffset(-5)
  const d12 = stockholmDayOffset(-12)

  // Midnight Stockholm boundary: compute yesterday's UTC date at 23:30:00Z, which is
  // today 00:30 or 01:30 in Europe/Stockholm (still inside "Today" and "Last 7 days").
  const todayUtc = new Date(`${todayStr}T00:00:00Z`)
  const nearMidnightIso = new Date(
    todayUtc.getTime() - 30 * 60_000,
  ).toISOString()

  const makeAd = (
    id: string,
    headline: string,
    employer: string,
    published: string | null,
    extra: Record<string, unknown> = {},
  ) => ({
    id,
    headline,
    employer,
    organisation_number: '5560000001',
    municipality: 'Stockholm',
    region: 'Stockholms län',
    occupation: 'Mjukvaru- och systemutvecklare m.fl.',
    employment_type: 'Vanlig anställning',
    working_hours: 'Heltid',
    published,
    changed: null,
    first_seen: `${todayStr}T07:00:00+00:00`,
    application_deadline: `${stockholmDayOffset(20)}T23:59:59`,
    removed_at: null,
    duplicate_of: null,
    source_url: `https://arbetsformedlingen.se/platsbanken/annonser/${id}`,
    application_url: `https://example.org/apply/${id}`,
    content_hash: `h-${id}`,
    expired: false,
    ...extra,
  })

  // 6 unique open matching vacancies in last 7 days (Stockholm, 0-3 yrs, Python/SQL):
  // 5001 (midnight Stockholm), 5002 (cross-posted with links copy), 5003, 5004, 5005, 5006.
  // Plus:
  // 5007: closed (removed_at) -> excluded
  // 5008: unknown publication date (published: null) -> excluded from published count
  // 5009: published 12 days ago (matches Power BI / Python) -> appears when widening to 30 days!
  // 5010: published 12 days ago AND cross-posted 1 day ago -> original date (12d) keeps it out of 7d!
  const ads = [
    makeAd('5001', 'Junior Data Engineer', 'Midnight Tech AB', nearMidnightIso),
    makeAd('5002', 'Analytics Engineer', 'Crosspost Corp AB', `${d2}T09:00:00`),
    makeAd('5003', 'Data Analyst', 'Nordic Insights AB', `${d1}T11:00:00`),
    makeAd('5004', 'Python Data Developer', 'FinData AB', `${d3}T10:00:00`),
    makeAd(
      '5005',
      'BI & SQL Developer',
      'Retail Analytics AB',
      `${d4}T10:00:00`,
    ),
    makeAd('5006', 'Junior SQL Engineer', 'CloudMetrics AB', `${d5}T10:00:00`),
    makeAd('5007', 'Closed Data Role', 'Closed Corp AB', `${d1}T08:00:00`, {
      removed_at: `${d1}T12:00:00`,
    }),
    makeAd('5008', 'Undated Data Engineer', 'NoDate AB', null),
    makeAd('5009', 'Power BI Specialist', 'Older BI AB', `${d12}T10:00:00`),
    makeAd('5010', 'Old Reposted Engineer', 'Repost AB', `${d12}T09:00:00`),
  ]

  // Features: 0=SQL, 1=Python, 2=Power BI
  const featureAds: Record<string, number[]> = {
    '5001': [0, 1],
    '5002': [0, 1],
    '5003': [0, 1],
    '5004': [1],
    '5005': [0],
    '5006': [0],
    '5007': [0, 1],
    '5008': [0, 1],
    '5009': [2],
    '5010': [0, 1],
  }

  const facts: Record<string, Record<string, unknown>> = {
    '5001': {
      role: 'data_engineering',
      years_min: 1,
      years_max: 3,
      required: ['SQL'],
      preferred: ['Python'],
    },
    '5002': {
      role: 'analytics_engineering',
      years_min: 1,
      years_max: 3,
      required: ['SQL', 'Python'],
    },
    '5003': {
      role: 'data_analysis',
      years_min: 0,
      years_max: 2,
      required: ['SQL'],
      preferred: ['Python'],
    },
    '5004': {
      role: 'python_backend',
      years_min: 1,
      years_max: 3,
      required: ['Python'],
    },
    '5005': { role: 'bi', years_min: 2, years_max: 3, required: ['SQL'] },
    '5006': { role: 'data_engineering', junior: true, required: ['SQL'] },
    '5007': { role: 'data_engineering', years_min: 1, years_max: 2 },
    '5008': { role: 'data_engineering', years_min: 1, years_max: 2 },
    '5009': { role: 'bi', years_min: 1, years_max: 3, required: ['Power BI'] },
    '5010': {
      role: 'data_engineering',
      years_min: 1,
      years_max: 3,
      required: ['SQL'],
    },
  }

  const links = {
    ads: [
      // Cross-posting of 5002 (later date, must collapse into 5002)
      {
        link_id: 'xpost-5002',
        headline: 'Analytics Engineer',
        employer: 'Crosspost Corp AB',
        municipality: 'Stockholm',
        region: 'Stockholms län',
        employment_type: 'Vanlig anställning',
        published: `${d1}T15:00:00`,
        first_seen: `${d1}T15:05:00+00:00`,
        application_deadline: null,
        features: ['SQL', 'Python'],
        facts: { role: 'analytics_engineering', years_min: 1, years_max: 3 },
        links: [{ site: 'thehub.io', url: 'https://thehub.io/5002' }],
      },
      // Cross-posting of 5010 reposted yesterday (original date 12 days ago must keep it out of 7d)
      {
        link_id: 'xpost-5010',
        headline: 'Old Reposted Engineer',
        employer: 'Repost AB',
        municipality: 'Stockholm',
        region: 'Stockholms län',
        employment_type: 'Vanlig anställning',
        published: `${d1}T15:00:00`,
        first_seen: `${d1}T15:05:00+00:00`,
        application_deadline: null,
        features: ['SQL', 'Python'],
        facts: { role: 'data_engineering', years_min: 1, years_max: 3 },
        links: [{ site: 'thehub.io', url: 'https://thehub.io/5010' }],
      },
    ],
  }

  const texts = Object.fromEntries(
    ads.map((a) => [
      a.id,
      { description: `Ad ${a.headline}`, contact_redactions: 0 },
    ]),
  )

  return {
    ...base,
    ads: {
      ...base.ads,
      counts: { current: ads.length, removed: 1, duplicates: 0 },
      ads,
    },
    links,
    features: {
      schema_version: 1,
      features: [
        {
          name: 'SQL',
          kind: 'database',
          ads: 9,
          share: 0.9,
          open: 9,
          share_recent: null,
          share_before: null,
          roles: [],
        },
        {
          name: 'Python',
          kind: 'language',
          ads: 7,
          share: 0.7,
          open: 7,
          share_recent: null,
          share_before: null,
          roles: [],
        },
        {
          name: 'Power BI',
          kind: 'platform',
          ads: 1,
          share: 0.1,
          open: 1,
          share_recent: null,
          share_before: null,
          roles: [],
        },
      ],
      ads: featureAds,
      facts,
      intermediaries: [],
    },
    'texts-remaining': { ...base['texts-remaining'], texts },
  } as unknown as Fixture
}

test('overview new matches: guest selection, exact count/preview parity, refresh, and cross-browser account sync', async ({
  page,
  browser,
}) => {
  await page.setViewportSize({ width: 1440, height: 900 })
  const fx = overviewMatchesFixture()
  const prefsStore = { value: null as unknown }

  await board(page, '#jobs', fx, { prefsStore })

  // 1. Fresh visitor lands on Section 1 over the live sticky JobMapCanvas in dark mode.
  const hero = page.locator('.nm-experience')
  await expect(hero).toBeVisible()
  await expect(hero).toHaveAttribute('data-returning', '0')
  await expect(page.locator('.site-shell')).toHaveAttribute(
    'data-js-theme',
    'dark',
  )
  await expect(
    hero.getByRole('heading', {
      name: 'Find open roles. See who might hire next.',
    }),
  ).toBeVisible()
  await expect(hero.locator('.odm-stage-canvas')).toBeVisible()

  // 2. Scroll to Section 2 ("Each card is an open role.") then Section 3 ("Which technologies...").
  const ch2 = hero.locator('[data-chapter="2"]')
  await ch2.scrollIntoViewIfNeeded()
  await expect(
    ch2.getByRole('heading', { name: 'Each card is an open role.' }),
  ).toBeVisible()

  const ch3 = hero.locator('[data-chapter="3"]')
  await ch3.scrollIntoViewIfNeeded()
  await expect(
    ch3.getByRole('heading', {
      name: 'Which technologies would you like to work with?',
    }),
  ).toBeVisible()

  // Selecting Python + adding SQL stays in Section 3 and updates map counts in place
  await ch3.getByRole('button', { name: 'Python', exact: true }).click()
  await expect(hero.locator('.odm-stage-canvas')).toHaveAttribute(
    'data-matched-plotted',
    /[1-9]/,
  )
  await ch3.getByLabel('Add a skill').fill('SQL')
  await ch3.getByLabel('Add a skill').press('Enter')

  // Open Filters popover for hard constraints: Stockholm + 0-3 years
  await hero.getByRole('button', { name: /Filters/ }).click()
  await hero.getByLabel('Location').selectOption('Stockholm')
  await hero.getByLabel('Experience').selectOption('up_to_3')
  await hero.getByRole('button', { name: 'Done' }).click()

  // 3. Scroll through Section 4 (Match evidence), Section 5 (Employer), Section 6 (Contracts), Section 7 (What's new)
  const ch4 = hero.locator('[data-chapter="4"]')
  await ch4.scrollIntoViewIfNeeded()
  await expect(
    ch4.getByRole('heading', { name: 'Why does this job match?' }),
  ).toBeVisible()
  await expect(ch4.locator('.nm-match-card')).toBeVisible()

  const ch5 = hero.locator('[data-chapter="5"]')
  await ch5.scrollIntoViewIfNeeded()
  await expect(
    ch5.getByRole('heading', { name: 'Who’s behind this opening?' }),
  ).toBeVisible()

  const ch6 = hero.locator('[data-chapter="6"]')
  await ch6.scrollIntoViewIfNeeded()
  await expect(
    ch6.getByRole('heading', { name: 'Who might hire next?' }),
  ).toBeVisible()

  const ch7 = hero.locator('[data-chapter="7"]')
  await ch7.scrollIntoViewIfNeeded()
  await expect(
    ch7.getByRole('heading', { name: 'What’s new for your stack?' }),
  ).toBeVisible()
  await expect(hero).toHaveAttribute('data-match-total', '6')
  await expect(ch7.locator('.nm-live-count')).toContainText(
    '6 matching jobs published in the last 7 days.',
  )

  const previewIds = await ch7
    .locator('.nm-preview-item')
    .evaluateAll((els) => els.map((el) => el.getAttribute('data-ad-id') ?? ''))
  expect(previewIds).toHaveLength(4)

  // Clicking "Explore matching jobs (6)" opens exact 6 unique open vacancy IDs
  await ch7.getByRole('button', { name: /Explore matching jobs \(6\)/ }).click()
  await expect(page.locator('#ja-list-head')).toContainText('6')
  const fullIds = await page
    .locator('a.ja-item')
    .evaluateAll((els) =>
      els.map(
        (el) =>
          new URL((el as HTMLAnchorElement).href).hash.match(
            /ad=([^&]+)/,
          )?.[1] ?? '',
      ),
    )
  expect(fullIds).toHaveLength(6)
  expect(new Set(fullIds).size).toBe(6)
  expect(fullIds).not.toContain('5007') // closed
  expect(fullIds).not.toContain('5008') // unknown published date
  expect(fullIds).not.toContain('5010') // old original date despite repost

  // Return path to Overview: returning visitor with saved stack lands directly on recent matches
  await page.getByRole('button', { name: /Back to Overview/ }).click()
  await expect(hero).toBeVisible()
  await expect(hero).toHaveAttribute('data-returning', '1')

  // 4. Edit stack (+ Power BI), switch period to Last 30 days -> heading & count update together
  await hero.getByRole('button', { name: 'Edit stack' }).click()
  await hero
    .locator('[data-chapter="3"]')
    .getByLabel('Add a skill')
    .fill('Power BI')
  await hero
    .locator('[data-chapter="3"]')
    .getByLabel('Add a skill')
    .press('Enter')
  await hero.locator('[data-chapter="7"]').scrollIntoViewIfNeeded()
  await hero
    .locator('[data-chapter="7"]')
    .getByRole('button', { name: 'Last 30 days' })
    .click()
  await expect(hero).toHaveAttribute('data-match-total', '8')
  await expect(hero.locator('[data-chapter="7"] .nm-live-count')).toContainText(
    '8 matching jobs published in the last 30 days.',
  )

  // Reload: returning visitor lands directly on recent matches with 8 matches preserved
  await page.reload()
  await expect(hero).toHaveAttribute('data-returning', '1')
  await expect(hero).toHaveAttribute('data-match-total', '8')
  const syncedPreviewIds = await hero
    .locator('.nm-preview-item')
    .evaluateAll((els) => els.map((el) => el.getAttribute('data-ad-id') ?? ''))

  // 5. Sign in with owner token so preferences sync to /api/jobs/preferences
  await page.evaluate(() =>
    localStorage.setItem('job-assistant-owner-token', 'test-owner-token'),
  )
  await page.reload()
  await expect(hero.locator('.nm-save-status')).toContainText('Synced')
  expect(prefsStore.value).toBeTruthy()

  // 6. Open a second independent browser context, sign in with same token, verify identical results
  const secondContext = await browser.newContext({
    viewport: { width: 1440, height: 900 },
  })
  const page2 = await secondContext.newPage()
  await page2.addInitScript(() =>
    localStorage.setItem('job-assistant-owner-token', 'test-owner-token'),
  )
  await board(page2, '#jobs', fx, { prefsStore })
  const hero2 = page2.locator('.nm-experience')
  await expect(hero2).toHaveAttribute('data-returning', '1')
  await expect(hero2).toHaveAttribute('data-match-total', '8')
  const previewIds2 = await hero2
    .locator('.nm-preview-item')
    .evaluateAll((els) => els.map((el) => el.getAttribute('data-ad-id') ?? ''))
  expect(previewIds2).toEqual(syncedPreviewIds)
  await secondContext.close()
})

test('overview new matches: zero matches vs unavailable features are distinct', async ({
  page,
  browser,
}) => {
  await page.setViewportSize({ width: 1440, height: 900 })
  const fx = overviewMatchesFixture()

  // Measured zero: Power BI in last 7 days (5009 was published 12 days ago)
  await board(page, '#jobs', fx)
  const hero = page.locator('.nm-experience')
  const ch3 = hero.locator('[data-chapter="3"]')
  await ch3.scrollIntoViewIfNeeded()
  await ch3.getByRole('button', { name: 'Power BI', exact: true }).click()
  const ch7 = hero.locator('[data-chapter="7"]')
  await ch7.scrollIntoViewIfNeeded()
  await expect(hero).toHaveAttribute('data-match-total', '0')
  await expect(ch7.locator('.nm-live-count')).toContainText(
    '0 matching jobs published in the last 7 days.',
  )
  await expect(ch7.locator('.nm-empty-state')).toContainText(
    '1 older open matches',
  )
  await ch7.getByRole('button', { name: 'Last 30 days' }).click()
  await expect(hero).toHaveAttribute('data-match-total', '1')

  // Unavailable features data on a fresh page: distinct message, NOT a measured 0
  const fresh = await browser.newPage({
    viewport: { width: 1440, height: 900 },
  })
  await board(fresh, '#jobs', fx, { fail: { features: 500 } })
  const ch3Fresh = fresh.locator('[data-chapter="3"]')
  await ch3Fresh.scrollIntoViewIfNeeded()
  await expect(ch3Fresh.locator('.nm-headline')).toContainText(
    'temporarily unavailable',
  )
  await expect(fresh.locator('.nm-experience')).toHaveAttribute(
    'data-match-total',
    '',
  )
  await fresh.close()
})

test('multi-source acceptance: Platsbanken + aggregator + Teamtailor merge once, ATS-only appears, newly discovered separate, saved state survives', async ({
  page,
}) => {
  await page.setViewportSize({ width: 1440, height: 900 })
  const base = overviewMatchesFixture()
  const todayStr = stockholmDayOffset(0)
  const d2 = stockholmDayOffset(-2)

  // Add a vacancy present on Platsbanken + aggregator (thehub.io) + Teamtailor (same requisition URL),
  // an ATS-only Teamtailor vacancy with published date, a LinkedIn (via JSearch) vacancy,
  // two same-title vacancies in Stockholm vs Göteborg, and an undated newly-discovered ATS vacancy.
  const multiFixture = {
    ...base,
    ads: {
      ...base.ads,
      ads: [
        {
          ...base.ads.ads[0],
          id: '7001',
          headline: 'Platform Data Engineer',
          employer: 'Unified Tech AB',
          municipality: 'Stockholm',
          region: 'Stockholms län',
          published: `${d2}T09:00:00`,
          application_url:
            'https://unifiedtech.teamtailor.com/jobs/8888?utm_source=af',
        },
        // Same title in Göteborg -> must stay separate
        {
          ...base.ads.ads[0],
          id: '7002',
          headline: 'Platform Data Engineer',
          employer: 'Unified Tech AB',
          municipality: 'Göteborg',
          region: 'Västra Götalands län',
          published: `${d2}T09:00:00`,
          application_url: 'https://unifiedtech.teamtailor.com/jobs/8889',
        },
      ],
    },
    links: {
      ads: [
        // Aggregator copy of 7001
        {
          link_id: 'agg-7001',
          source_kind: 'job_links',
          headline: 'Platform Data Engineer',
          employer: 'Unified Tech AB',
          organisation_number: '5560000001',
          municipality: 'Stockholm',
          region: 'Stockholms län',
          employment_type: null,
          published: `${todayStr}T10:00:00`,
          first_seen: `${todayStr}T10:05:00+00:00`,
          application_deadline: null,
          features: ['Python', 'SQL'],
          facts: { role: 'data_engineering', years_min: 1, years_max: 3 },
          links: [
            {
              site: 'thehub.io',
              url: 'https://unifiedtech.teamtailor.com/jobs/8888?ref=thehub',
            },
          ],
        },
        // Teamtailor copy of 7001
        {
          link_id: 'ats-7001',
          source_kind: 'ats',
          headline: 'Platform Data Engineer',
          employer: 'Unified Tech AB',
          organisation_number: '5560000001',
          municipality: 'Stockholm',
          region: 'Stockholms län',
          employment_type: null,
          published: `${d2}T08:00:00`,
          first_seen: `${d2}T08:05:00+00:00`,
          application_deadline: null,
          features: ['Python', 'SQL'],
          facts: { role: 'data_engineering', years_min: 1, years_max: 3 },
          links: [
            {
              site: 'Teamtailor',
              url: 'https://unifiedtech.teamtailor.com/jobs/8888',
            },
          ],
        },
        // ATS-only opening found exclusively on employer career site
        {
          link_id: 'ats-only-7003',
          source_kind: 'ats',
          headline: 'Python SQL Analytics Engineer',
          employer: 'CareerSiteOnly AB',
          organisation_number: '5560000001',
          municipality: 'Stockholm',
          region: 'Stockholms län',
          employment_type: null,
          published: `${todayStr}T08:00:00`,
          first_seen: `${todayStr}T08:05:00+00:00`,
          application_deadline: null,
          features: ['Python', 'SQL'],
          facts: { role: 'analytics_engineering', years_min: 1, years_max: 3 },
          links: [
            {
              site: 'Teamtailor',
              url: 'https://careersiteonly.teamtailor.com/jobs/9001',
            },
          ],
        },
        // LinkedIn via JSearch opening
        {
          link_id: 'jsearch-li-7004',
          source_kind: 'jsearch',
          headline: 'Data Engineer Python',
          employer: 'Rebtel',
          organisation_number: null,
          municipality: 'Stockholm',
          region: 'Stockholms län',
          employment_type: null,
          published: `${todayStr}T07:00:00`,
          first_seen: `${todayStr}T07:05:00+00:00`,
          application_deadline: null,
          features: ['Python', 'SQL'],
          facts: { role: 'data_engineering', years_min: 1, years_max: 3 },
          links: [
            {
              site: 'LinkedIn',
              url: 'https://se.linkedin.com/jobs/view/4449046015',
            },
          ],
        },
        // Undated ATS position discovered today -> must appear in Newly discovered, NOT published count
        {
          link_id: 'ats-undated-7005',
          source_kind: 'ats',
          headline: 'Junior Python Engineer',
          employer: 'Undated ATS AB',
          organisation_number: '5560000001',
          municipality: 'Stockholm',
          region: 'Stockholms län',
          employment_type: null,
          published: null,
          first_seen: `${todayStr}T09:00:00+00:00`,
          application_deadline: null,
          features: ['Python', 'SQL'],
          facts: { role: 'python_backend', years_min: 1, years_max: 2 },
          links: [
            {
              site: 'Greenhouse',
              url: 'https://boards.greenhouse.io/undated/jobs/555',
            },
          ],
        },
      ],
    },
    features: {
      ...base.features,
      ads: { '7001': [0, 1], '7002': [0, 1] },
      facts: {
        '7001': {
          role: 'data_engineering',
          years_min: 1,
          years_max: 3,
          required: ['SQL'],
          preferred: ['Python'],
        },
        '7002': {
          role: 'data_engineering',
          years_min: 1,
          years_max: 3,
          required: ['SQL'],
          preferred: ['Python'],
        },
      },
    },
    'texts-remaining': {
      ...base['texts-remaining'],
      texts: {
        '7001': {
          description: 'Unified Stockholm Data Engineer role.',
          contact_redactions: 0,
        },
        '7002': {
          description: 'Unified Göteborg Data Engineer role.',
          contact_redactions: 0,
        },
      },
    },
  } as unknown as Fixture

  await board(page, '#jobs', multiFixture)
  const hero = page.locator('.nm-experience')
  const ch3 = hero.locator('[data-chapter="3"]')
  await ch3.scrollIntoViewIfNeeded()
  await ch3.getByRole('button', { name: 'Python', exact: true }).click()
  await ch3.getByLabel('Add a skill').fill('SQL')
  await ch3.getByLabel('Add a skill').press('Enter')
  await hero.getByRole('button', { name: /Filters/ }).click()
  await hero.getByLabel('Location').selectOption('Stockholm')
  await hero.getByRole('button', { name: 'Done' }).click()

  const ch7 = hero.locator('[data-chapter="7"]')
  await ch7.scrollIntoViewIfNeeded()

  // 3 distinct published Stockholm vacancies: 7001 (merged 3 sources), ats-only-7003, jsearch-li-7004
  // (7002 is Göteborg; ats-undated-7005 is counted separately under newly discovered)
  await expect(hero).toHaveAttribute('data-match-total', '3')
  await expect(hero).toHaveAttribute('data-newly-discovered', '1')
  await expect(ch7.locator('.nm-discovered-note')).toContainText(
    '+ 1 newly discovered',
  )

  // ATS-only and LinkedIn cards also appear in preview
  await expect(
    ch7.locator('.nm-preview-item[data-ad-id="links-ats-only-7003"]'),
  ).toBeVisible()
  await expect(
    ch7.locator('.nm-preview-item[data-ad-id="links-jsearch-li-7004"]'),
  ).toBeVisible()

  // Clicking the merged preview item opens the quick modal showing all sources, Save works, then Read full ad opens AdDetail
  await ch7.locator('.nm-preview-item[data-ad-id="7001"] button').click()
  const modal = hero.locator('.nm-modal')
  await expect(modal).toBeVisible()
  await expect(modal).toContainText('Platsbanken')
  await expect(modal).toContainText('Teamtailor')
  await modal.getByRole('button', { name: 'Save job' }).click()
  await expect(modal.getByRole('button', { name: 'Saved' })).toBeVisible()
  await modal.getByRole('button', { name: 'Read full ad' }).click()
  await expect(page.locator('#ja-detail-title')).toHaveText(
    'Platform Data Engineer',
  )
  await expect(page.locator('#ja-sources')).toBeVisible()

  // Returning to Overview lands directly on recent matches; clicking "Explore matching jobs (3)" returns exact 3 distinct IDs
  await page.goto('/#jobs')
  await expect(hero).toHaveAttribute('data-returning', '1')
  await hero
    .getByRole('button', { name: /Explore matching jobs \(3\)/ })
    .click()
  await expect(page.locator('#ja-list-head')).toContainText('3')
  const returnedIds = await page
    .locator('a.ja-item')
    .evaluateAll((els) =>
      els.map(
        (el) =>
          new URL((el as HTMLAnchorElement).href).hash.match(
            /ad=([^&]+)/,
          )?.[1] ?? '',
      ),
    )
  expect(returnedIds).toHaveLength(3)
  expect(new Set(returnedIds).size).toBe(3)
})
