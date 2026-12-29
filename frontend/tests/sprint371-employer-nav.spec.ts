/**
 * Sprint 3.7.1 Playwright regression tests:
 * - Employer directory copy & collapsible advanced filters
 * - Employer -> Ad -> in-app Back & browser Back
 * - Filtered Map -> Ad -> Contextual Employer Brick -> Employer Profile -> Back -> Ad -> Back -> Filtered Map
 * - Rapid ad switching (no stale employer brick) & missing org_number graceful handling
 * - Direct employer URL + refresh fallback (never ejects user from app)
 * - Upcoming contract & career-board internal detail (never auto-navigates externally; explicit View original source ↗)
 * - Historical/missing ad graceful handling + Mobile layout (390x844) + Light/Dark theme
 */
import { test, expect } from './test'
import { board } from './job-board-helpers'
import { jobAssistantFixture } from './fixtures/job-assistant'

function employerIndexFixture() {
  return {
    schema: 1,
    generated_at: '2026-12-21T00:00:00Z',
    employers: [
      {
        org: '5560000001',
        name: 'Nordic Data AB',
        legal_name: 'Nordic Data AB',
        business_model: 'product_or_direct',
        industry: 'IT & Software',
        size_band: 'medium_50_249',
        city: 'Stockholm',
        open: 3,
        ads_12m: 12,
        ads_total: 24,
        last_ad: '2026-12-20',
        hiring_status: 'hiring_now',
        junior_open: 1,
        junior_12m: 3,
        junior_total: 6,
        grad_12m: 1,
        top_skills: ['Python', 'SQL', 'Azure', 'dbt'],
        employees: 120,
        emp_yoy_pct: 12.5,
        revenue: 150000000,
        rev_yoy_pct: 14.0,
        profit_margin: 11.2,
        ted_count: 2,
        ted_12m: 1,
        ted_sek: 5000000,
        shard_path: 'employers/shards/00.json',
      },
      {
        org: '5560000002',
        name: 'Cloud Analytics AB',
        legal_name: 'Cloud Analytics AB',
        business_model: 'consulting',
        industry: 'IT Consulting',
        size_band: 'small_10_49',
        city: 'Göteborg',
        open: 1,
        ads_12m: 5,
        ads_total: 10,
        last_ad: '2026-12-18',
        hiring_status: 'hiring_now',
        junior_open: 0,
        junior_12m: 0,
        junior_total: 0,
        grad_12m: 0,
        top_skills: ['TypeScript', 'React', 'AWS'],
        employees: 35,
        emp_yoy_pct: 2.0,
        revenue: 40000000,
        rev_yoy_pct: 5.0,
        profit_margin: 8.0,
        ted_count: 0,
        ted_12m: 0,
        ted_sek: 0,
        shard_path: 'employers/shards/01.json',
      },
    ],
  }
}

async function setupFixture(page: Parameters<typeof board>[0], hash: string) {
  const f = jobAssistantFixture()
  // Ensure first two ads have distinct org numbers and a third has no org number
  if (f.ads.ads[0]) f.ads.ads[0].organisation_number = '5560000001'
  if (f.ads.ads[1]) f.ads.ads[1].organisation_number = '5560000002'
  if (f.ads.ads[2]) f.ads.ads[2].organisation_number = null

  f.organisations.organisations['5560000001'] = {
    name: 'Nordic Data AB',
    sector: 'company',
    open: { ads: 3, elsewhere: 0, career_board: 1 },
    awards: [
      {
        publication_number: '210042-2026',
        title: 'Data Platform Modernisation Framework',
        buyer: 'Region Stockholm',
        published: '2026-12-01',
        decided: '2026-11-20',
        signed: '2026-11-28',
        value: 12000000,
        currency: 'SEK',
        winners: 1,
        kind: 'signed',
        intensity: 'high',
        place: { scope: 'counties', counties: ['Stockholms län'] },
        roles: [['data_engineer', 'CPV 72310000']],
        skills: [{ skill: 'Python', matched: 'Python' }],
        url: 'https://ted.europa.eu/en/notice/-/detail/210042-2026',
      },
    ],
    positions: [
      {
        title: 'Analytics Engineer (Career Page)',
        url: 'https://example.com/jobs/analytics-engineer',
        first_seen: '2026-12-19',
        role: 'analytics_engineering',
        municipality: 'Stockholm',
        county: 'Stockholms län',
      },
    ],
    skills: {
      asked: [
        ['Python', 10],
        ['SQL', 9],
      ],
      open: {},
    },
  } as unknown as (typeof f.organisations.organisations)['5560000001']

  await page.route('**/data/job-assistant/employers/index.json', (route) =>
    route.fulfill({ json: employerIndexFixture() }),
  )
  await page.route('**/data/job-assistant/employers/shards/*.json', (route) =>
    route.fulfill({ json: { schema: 1, employers: {} } }),
  )
  await board(page, hash, f)
  return f
}

test('direct employer URL works on refresh and falls back to employers directory', async ({
  page,
}) => {
  await setupFixture(page, '#jobbricks?tab=employers&org=5560000001')
  await expect(page.locator('#ja-dossier-title')).toHaveText('Nordic Data AB')

  await page.reload()
  await expect(page.locator('#ja-dossier-title')).toHaveText('Nordic Data AB')

  // Direct load has no prior internal history: clicking Back goes to Employers directory, never leaves app
  await page.locator('.ja-back-inline').click()
  await expect(page).toHaveURL(/#jobbricks\?tab=employers/)
  await expect(
    page.locator(
      'input[aria-label="Search employer"], input[aria-label="Sök arbetsgivare"]',
    ),
  ).toBeVisible()
  // Accurate copy check: never "0 open (hired before)"
  await expect(page.locator('body')).not.toContainText(/hired before/i)
})

test('employer profile -> ad -> in-app Back and browser Back return to employer profile', async ({
  page,
}) => {
  await setupFixture(page, '#jobbricks?tab=employers&org=5560000001')
  await expect(page.locator('#ja-dossier-title')).toHaveText('Nordic Data AB')

  // Open an ad from the Employer Profile's Open positions section
  await page
    .locator('.ja-dossier-open-ads .jb-brick-wall button')
    .first()
    .click()
  await expect(page.locator('#ja-detail-title')).toBeVisible()
  await expect(page).toHaveURL(/ad=/)

  // In-app Back must return to the Employer Profile (not Map)
  await page.locator('.ja-back').click()
  await expect(page.locator('#ja-dossier-title')).toHaveText('Nordic Data AB')
  await expect(page).toHaveURL(/tab=employers&org=5560000001/)

  // Re-open ad and test browser Back
  await page
    .locator('.ja-dossier-open-ads .jb-brick-wall button')
    .first()
    .click()
  await expect(page.locator('#ja-detail-title')).toBeVisible()
  await page.goBack()
  await expect(page.locator('#ja-dossier-title')).toHaveText('Nordic Data AB')
})

test('filtered Map -> Ad -> Employer Brick -> Employer Profile -> Back -> Ad -> Back -> Filtered Map', async ({
  page,
}) => {
  const f = await setupFixture(page, '#jobbricks?tab=ads&role=data_engineer')
  const firstAdId = f.ads.ads[0].id

  // Navigate to AdDetail preserving Map filter context
  await page.evaluate((id) => {
    const p = new URLSearchParams(window.location.hash.split('?')[1] || '')
    p.set('ad', id)
    history.pushState(
      { navIdx: 1, returnLabel: 'Back to the map' },
      '',
      `#jobbricks?${p.toString()}`,
    )
    window.dispatchEvent(new HashChangeEvent('hashchange'))
  }, firstAdId)

  await expect(page.locator('#ja-detail-title')).toBeVisible()

  // Contextual Employer Brick sits inside the collapsed About the employer fold below the ad
  await page
    .locator('.ja-ad-secondary details.ja-fold summary', {
      hasText: /About the employer/i,
    })
    .click()
  const brick = page.locator('.ja-employer-brick')
  await expect(brick).toBeVisible()
  await expect(brick).toHaveAttribute('data-employer-org', '5560000001')
  await expect(brick).toContainText('Nordic Data AB')
  await expect(brick.locator('button, a')).toHaveCount(0)

  // Click Employer Brick -> opens Employer Profile
  await brick.click()
  await expect(page.locator('#ja-dossier-title')).toHaveText('Nordic Data AB')
  await expect(page).toHaveURL(/tab=employers&org=5560000001/)

  // Back -> restores exact Advertisement
  await page.locator('.ja-back-inline').click()
  await expect(page.locator('#ja-detail-title')).toBeVisible()
  await expect(page).toHaveURL(new RegExp(`ad=${firstAdId}`))

  // Back again -> restores original Filtered Map (role=data_engineer preserved!)
  await page.locator('.ja-back').click()
  await expect(page).toHaveURL(/role=data_engineer/)
  await expect(page.locator('#ja-detail-title')).toHaveCount(0)
})

test('rapid ad switching never shows stale employer brick and missing org does not break rendering', async ({
  page,
}) => {
  const f = await setupFixture(
    page,
    `#jobbricks?tab=ads&ad=${jobAssistantFixture().ads.ads[0].id}`,
  )
  const ad1 = f.ads.ads[0].id
  const ad2 = f.ads.ads[1].id
  const adNoOrg = f.ads.ads[2].id

  await expect(page.locator('.ja-employer-brick')).toHaveAttribute(
    'data-employer-org',
    '5560000001',
  )

  // Switch rapidly to ad2 (5560000002)
  await page.evaluate((id) => {
    window.location.hash = `#jobbricks?tab=ads&ad=${id}`
  }, ad2)
  await expect(page.locator('.ja-employer-brick')).toHaveAttribute(
    'data-employer-org',
    '5560000002',
  )
  await expect(page.locator('.ja-employer-brick')).toContainText(
    'Cloud Analytics AB',
  )

  // Switch to ad without organisation_number: brick omitted cleanly, ad still renders
  await page.evaluate((id) => {
    window.location.hash = `#jobbricks?tab=ads&ad=${id}`
  }, adNoOrg)
  await expect(page.locator('#ja-detail-title')).toBeVisible()
  await expect(page.locator('.ja-employer-brick')).toHaveCount(0)

  // Switch back to ad1
  await page.evaluate((id) => {
    window.location.hash = `#jobbricks?tab=ads&ad=${id}`
  }, ad1)
  await expect(page.locator('.ja-employer-brick')).toHaveAttribute(
    'data-employer-org',
    '5560000001',
  )
})

test('Upcoming contract and career-board detail open internally with explicit external source link', async ({
  page,
}) => {
  await setupFixture(
    page,
    '#jobbricks?tab=upcoming&uview=contracts&days=30&item=contract::210042-2026::5560000001',
  )

  await expect(page.locator('#ja-upcoming-detail-title')).toContainText(
    'Data Platform Modernisation Framework',
  )
  await expect(page.locator('.ja-upcoming-detail')).toContainText(
    'Region Stockholm',
  )

  // Explicit external link exists and opens in new tab
  const extLink = page.locator('.ja-upcoming-detail a[target="_blank"]')
  await expect(extLink).toHaveAttribute('href', /ted\.europa\.eu/)
  await expect(extLink).toContainText('↗')

  // Clicking View employer -> navigates internally to Employer Dossier
  await page.locator('.ja-upcoming-detail .ja-actions button').first().click()
  await expect(page.locator('#ja-dossier-title')).toHaveText('Nordic Data AB')

  // Back returns to Upcoming contract detail with days=30 preserved
  await page.locator('.ja-back-inline').click()
  await expect(page.locator('#ja-upcoming-detail-title')).toContainText(
    'Data Platform Modernisation Framework',
  )
  await expect(page).toHaveURL(/days=30/)

  // Career-board internal detail
  await page.evaluate(() => {
    window.location.hash = '#jobbricks?tab=upcoming&item=pos::5560000001::0'
  })
  await expect(page.locator('#ja-upcoming-detail-title')).toContainText(
    'Analytics Engineer (Career Page)',
  )
  await expect(
    page.locator('.ja-upcoming-detail a[target="_blank"]'),
  ).toHaveAttribute('href', 'https://example.com/jobs/analytics-engineer')
})

test('historical/unavailable ad is handled gracefully and mobile layout has zero horizontal overflow', async ({
  page,
}) => {
  await page.setViewportSize({ width: 390, height: 844 })
  await setupFixture(
    page,
    '#jobbricks?tab=ads&ad=nonexistent-historical-ad-999',
  )
  await expect(
    page
      .locator('.ja-back, button:has-text("Back"), button:has-text("Tillbaka")')
      .first(),
  ).toBeVisible()

  // On a phone what is known about the employer is folded under the ad.
  const f = jobAssistantFixture()
  await page.evaluate((id) => {
    window.location.hash = `#jobbricks?tab=ads&ad=${id}`
  }, f.ads.ads[0].id)
  await page.getByText('About the employer').click()
  await expect(page.locator('.ja-employer-brick')).toBeVisible()
  const overflow = await page.evaluate(
    () => document.documentElement.scrollWidth > window.innerWidth + 1,
  )
  expect(overflow).toBe(false)
})

test.describe('on a phone', () => {
  test.use({ viewport: { width: 390, height: 844 } })

  test('filtered List -> Ad -> Employer -> Back -> Ad -> Back -> List', async ({
    page,
  }) => {
    await setupFixture(page, '#jobbricks?tab=ads&view=list&role=data_engineer')
    const first = page.locator('.mm-jobs a').first()
    const target = (await first.getAttribute('href'))!
    await first.click()
    await expect(page.locator('#ja-detail-title')).toBeVisible()
    const ad = page.url()
    await page.getByText('About the employer').click()
    await page.locator('.ja-employer-brick').click()
    await expect(page.locator('#ja-dossier-title')).toBeVisible()
    await page.goBack()
    await expect(page).toHaveURL(ad)
    await expect(page.locator('#ja-detail-title')).toBeVisible()
    await page.goBack()
    await expect(page).toHaveURL(/view=list/)
    await expect(page).toHaveURL(/role=data_engineer/)
    await expect(first).toHaveAttribute('href', target)
  })

  test('Menu -> Employers -> profile -> Ad -> Back -> the same profile', async ({
    page,
  }) => {
    await setupFixture(page, '#jobbricks?tab=ads')
    await page.getByRole('button', { name: 'Menu', exact: true }).click()
    await page.locator('.site-menu').getByText('Employers').click()
    await expect(page).toHaveURL(/tab=employers/)
    await page
      .getByRole('button', { name: /Nordic Data AB/ })
      .or(page.getByRole('link', { name: /Nordic Data AB/ }))
      .first()
      .click()
    await page.getByRole('button', { name: 'Employer profile' }).click()
    await expect(page.locator('#ja-dossier-title')).toHaveText('Nordic Data AB')
    await page
      .locator('.ja-dossier-open-ads .jb-brick-wall button')
      .first()
      .click()
    await expect(page.locator('#ja-detail-title')).toBeVisible()
    await page.goBack()
    await expect(page.locator('#ja-dossier-title')).toHaveText('Nordic Data AB')
  })

  test('a direct ad address goes back to the map, not out of the site', async ({
    page,
  }) => {
    await setupFixture(page, '#jobbricks?tab=ads&ad=1000')
    await expect(page.locator('#ja-detail-title')).toBeVisible()
    await expect(page.locator('.mm-setup')).toHaveCount(0)
    await page.locator('.ja-back').click()
    await expect(page.locator('.mm')).toBeVisible()
    await expect(page).not.toHaveURL(/ad=1000/)
  })
})
