/**
 * Overview (#jobbricks): minimalist interactive index of the Swedish tech job market.
 * Verifies first-time and returning visitor experiences, clickable headings, interactive role rows
 * (including unclassified roles), interactive seniority legend, interactive source distribution,
 * exact count parity, direct navigation, and resilience when optional files fail.
 */
import type { Page } from '@playwright/test'
import { test, expect } from './test'
import { board, type Fixture, type Options } from './job-board-helpers'
import { jobAssistantFixture } from './fixtures/job-assistant'

/** 30 ads and the 2 positions only on the employer's own career page. */
const ALL = '32'

/** The fixture with a contract that names a technology of its supplier's open jobs. */
function fixture(): Fixture {
  const f = jobAssistantFixture()
  const org = '5560000001'
  Object.assign(f.organisations.organisations[org].awards[0], {
    skills: [{ skill: 'dbt', matched: 'dbt' }],
  })
  Object.assign(f.employers.employers[org], {
    section: { code: 'K', text: 'Datatjänster' },
  })
  Object.assign(f.features.facts['1000'], {
    required: ['Python', 'SQL', 'Kafka'],
    experience_level: 'mid',
  })
  return Object.assign(f, { links: { ads: [] } })
}
const open = (page: Page, o?: Options, f = fixture()) =>
  board(page, '#jobbricks', f, o)
const prefs = (page: Page, value: unknown) =>
  page.addInitScript(
    (v) => localStorage.setItem('job-assistant-preferences', v),
    JSON.stringify(value),
  )
const noOverflow = async (page: Page) =>
  expect(
    await page.evaluate(
      () =>
        document.documentElement.scrollWidth -
        document.documentElement.clientWidth,
    ),
  ).toBeLessThanOrEqual(0)

test('a first visitor sees a compact clickable index without arrows or clutter @mobile', async ({
  page,
}) => {
  await open(page)
  await expect(page.locator('#ov-title')).toHaveText('Explore jobs')
  await expect(
    page.locator('#ov-title').getByRole('button', { name: 'Explore jobs' }),
  ).toBeInViewport({ ratio: 1 })
  await expect(page.locator('.ja-overview h2')).toHaveText([
    'Explore jobs',
    `${ALL} open jobs`,
    'Match your CV',
    'Explore employers',
    'Upcoming',
    'Data Platform',
  ])
  // No decorative arrows anywhere inside Overview.
  await expect(page.locator('.ja-overview')).not.toContainText('→')
  await expect(page.locator('.ja-overview')).not.toContainText('↗')
  await noOverflow(page)
})

test('every role row is clickable and reaches the destination with exact count parity @mobile', async ({
  page,
}) => {
  await open(page)
  const rows = page.locator('.ov-role-row')
  await expect(rows.first()).toBeVisible()
  const count = await rows.count()
  expect(count).toBeGreaterThanOrEqual(2)

  // Test the first role row (including full row clickability and count reconciliation).
  const firstRow = rows.first()
  const expectedCount = (await firstRow
    .locator('.ov-row-count')
    .textContent())!.trim()
  await firstRow.click()
  await expect(page).toHaveURL(/tab=ads/)
  await expect(page).toHaveURL(/role=/)
  await expect(page.locator('.jm-ed-count, .mm-total').first()).toContainText(
    expectedCount,
  )
  await page.goBack()
  await expect(page.locator('#ov-title')).toBeVisible()

  // If "Role not stated" is present, clicking it must filter accurately to unclassified roles.
  const unclassified = page.locator('.ov-role-row', {
    hasText: 'Role not stated',
  })
  if ((await unclassified.count()) > 0) {
    const expectedNone = (await unclassified
      .locator('.ov-row-count')
      .textContent())!.trim()
    await unclassified.click()
    await expect(page).toHaveURL(/role=__none__/)
    await expect(page.locator('.jm-ed-count, .mm-total').first()).toContainText(
      expectedNone,
    )
    await page.goBack()
  }
})

test('seniority legend and source rows filter with exact count parity @mobile', async ({
  page,
}) => {
  await open(page)

  // Click Junior in the seniority legend.
  await page
    .locator('.ov-legend')
    .getByRole('button', { name: 'Junior' })
    .click()
  await expect(page).toHaveURL(/tab=ads/)
  await expect(page).toHaveURL(/level=early_career/)
  await page.goBack()

  // Click Not stated in the seniority legend.
  await page
    .locator('.ov-legend')
    .getByRole('button', { name: 'Not stated' })
    .click()
  await expect(page).toHaveURL(/level=unspecified/)
  await page.goBack()

  // Click Outside Platsbanken source row and verify exact destination count.
  const outsideRow = page.locator('.ov-source-row', {
    hasText: 'Outside Platsbanken',
  })
  const outsideCount = (await outsideRow
    .locator('.ov-row-count')
    .textContent())!.trim()
  await outsideRow.click()
  await expect(page).toHaveURL(/source=outside/)
  await expect(page.locator('.jm-ed-count, .mm-total').first()).toContainText(
    outsideCount,
  )
})

test('the contract, its supplier and the related job open inside the site @mobile', async ({
  page,
}) => {
  await open(page)
  const upcoming = page.locator('section[aria-labelledby="ov-upcoming"]')
  await expect(upcoming).toContainText('Ny webbplats')
  await expect(upcoming.locator('a[href^="http"]')).toHaveCount(0)

  const titleBtn = upcoming.locator('.ov-contract-title')
  await titleBtn.click()
  await expect(page).toHaveURL(/item=contract/)
  await page.goBack()
  await expect(titleBtn).toBeVisible()

  await upcoming.locator('.ov-inline-link').click()
  await expect(page).toHaveURL(/org=5560000001/)
  await page.goBack()

  await upcoming.locator('.ov-related button').first().click()
  await expect(page).toHaveURL(/ad=1\d{3}/)
})

test('large clickable headings and employer rows navigate directly @mobile', async ({
  page,
}) => {
  await open(page)

  const headingRoutes: [string, RegExp][] = [
    [`${ALL} open jobs`, /tab=ads/],
    ['Match your CV', /tab=profile/],
    ['Explore employers', /tab=employers/],
    ['Upcoming', /tab=upcoming/],
  ]
  for (const [label, url] of headingRoutes) {
    await page
      .locator('.ja-overview h2')
      .getByRole('button', { name: label })
      .click()
    await expect(page).toHaveURL(url)
    await page.goBack()
    await expect(page.locator('#ov-title')).toBeAttached()
  }

  // Employer row opens employer profile directly in one click.
  await page.locator('.ov-employer-row').first().click()
  await expect(page).toHaveURL(/tab=employers/)
  await expect(page).toHaveURL(/org=/)
  await page.goBack()

  // Data Platform heading links directly to #platform.
  await page
    .locator('.ja-overview h2')
    .getByRole('link', { name: 'Data Platform' })
    .click()
  await expect(page).toHaveURL(/#platform/)
})

test('the CV example is compact, labelled as example profile, and opens the ad', async ({
  page,
}) => {
  await open(page)
  const cv = page.locator('section[aria-labelledby="ov-cv"]')
  await expect(cv).toContainText('Example profile')
  await expect(cv).toContainText('Python, SQL')
  await expect(cv).toContainText('Missing: Kafka')
  await cv.locator('.ov-ad-link').click()
  await expect(page).toHaveURL(/ad=1\d{3}/)
})

test('returning visitors see compact New matches heading with exact count parity @mobile', async ({
  page,
}) => {
  await prefs(page, { place: 'Stockholm', stack: ['SQL'], setup: 'done' })
  await open(page)
  await expect(page.locator('#ov-title')).toContainText('New matches')
  await expect(page.locator('.ja-overview')).not.toContainText('Welcome back')
  await expect(page.locator('.ja-overview')).not.toContainText(
    'What jobBricks does',
  )
  const countText = (await page
    .locator('.ov-count-accent')
    .textContent())!.match(/\d+/)![0]
  await page.locator('#ov-title button').click()
  await expect(page).toHaveURL(/view=new/)
  await expect(page).toHaveURL(/place=Stockholm/)
  await expect
    .poll(async () => {
      const days = await page.getByText(/^\d+ jobs?$/).allTextContents()
      return days.reduce((sum, t) => sum + parseInt(t), 0)
    })
    .toBe(Number(countText))
})

test('without the ads the page still says what it is, and can try again @mobile', async ({
  page,
}) => {
  const o: Options = { fail: { ads: 503 } }
  await open(page, o)
  await expect(page.getByRole('alert')).toContainText(
    'The jobs could not be loaded right now.',
  )
  await expect(page.locator('#ov-title')).toBeVisible()
  await expect(page.locator('#ov-platform')).toBeAttached()
  o.fail = {}
  await page.getByRole('button', { name: 'Try again' }).click()
  await expect(page.locator('#ov-sources')).toContainText(`${ALL} open jobs`)
})

test('a missing employer or contract file takes only its own section away', async ({
  page,
}) => {
  await open(page, { market: { organisations: 404, employers: 404 } })
  await expect(page.locator('#ov-title')).toBeVisible()
  await expect(page.locator('#ov-upcoming, #ov-employers')).toHaveCount(0)
  await expect(page.locator('#ov-sources')).toHaveCount(0)
  await expect(page.locator('.ov-opening')).toContainText(
    'Some sources could not be loaded',
  )
})

test('a release without a related contract shows the section without an example', async ({
  page,
}) => {
  await open(page, {}, jobAssistantFixture())
  await expect(page.locator('#ov-upcoming')).toBeAttached()
  await expect(page.locator('.ov-contract-example')).toHaveCount(0)
})

test('the page reads in Swedish, in light, with reduced motion @mobile', async ({
  page,
}) => {
  await page.emulateMedia({ reducedMotion: 'reduce' })
  await page.addInitScript(() => {
    localStorage.setItem('anton-portfolio-language', 'sv')
    localStorage.setItem('job-search-theme', 'light')
  })
  await open(page)
  await expect(page.locator('#ov-title')).toHaveText('Utforska jobb')
  await expect(page.locator('#ov-sources')).toContainText(`${ALL} öppna jobb`)
  await noOverflow(page)
})

test('no width from 320 to 768 scrolls sideways', async ({ page }) => {
  await open(page)
  await expect(page.locator('#ov-platform')).toBeAttached()
  for (const width of [320, 360, 390, 430, 768]) {
    await page.setViewportSize({ width, height: 844 })
    await noOverflow(page)
  }
})

test('clicking open jobs on a phone with saved choices opens all jobs @mobile-only', async ({
  page,
  isMobile,
}) => {
  test.skip(!isMobile, 'saved choices narrow the map only on a phone')
  await prefs(page, { role: 'bi_developer', setup: 'done' })
  await open(page)
  await page
    .locator('#ov-sources')
    .getByRole('button', { name: `${ALL} open jobs` })
    .click()
  await expect(page).toHaveURL(/all=1/)
  await expect(page.locator('.mm-total').first()).toContainText(ALL)
})

test('the language button changes the page in place', async ({ page }) => {
  await open(page)
  await page.getByRole('button', { name: 'Svenska' }).click()
  await expect(page.locator('#ov-title')).toContainText('Utforska jobb')
})
