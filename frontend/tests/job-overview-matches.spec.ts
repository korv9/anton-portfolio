/**
 * Overview (#jobbricks): what a first visitor and a returning one see, that the choices made there
 * reach the jobs with the same count, and that it stands without the files it can do without.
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
const section = (page: Page, name: string) =>
  page.getByRole('region', { name, exact: true })
const noOverflow = async (page: Page) =>
  expect(
    await page.evaluate(
      () =>
        document.documentElement.scrollWidth -
        document.documentElement.clientWidth,
    ),
  ).toBeLessThanOrEqual(0)

test('a first visitor sees what it is and both actions without scrolling @mobile', async ({
  page,
}) => {
  await open(page)
  await expect(page.locator('#ov-title')).toHaveText(
    'Find jobs.See what’s coming.',
  )
  for (const name of ['Explore jobs', 'Match my CV'])
    await expect(
      page.locator('.ov-hero').getByRole('button', { name }),
    ).toBeInViewport({ ratio: 1 })
  await expect(page.locator('.ov-stats')).toContainText(ALL)
  await expect(page.locator('.ja-overview h2')).toHaveText([
    'Find jobs.See what’s coming.',
    'More than one job board.',
    'Find your place in the market.',
    'See how well you fit.',
    'See beyond today’s job ads.',
    'Know who’s hiring.',
    'Under the hood.',
  ])
  await noOverflow(page)
})

test('the choices reach the jobs with the same count, and survive Back and a reload @mobile', async ({
  page,
}) => {
  await open(page)
  const match = section(page, 'Find your place in the market.')
  await match.getByRole('button', { name: 'Data engineering' }).click()
  await match.getByRole('button', { name: 'Stockholm' }).click()
  const go = match.getByRole('button', { name: /^Explore \d+ jobs?/ })
  const count = (await go.textContent())!.match(/\d+/)![0]
  expect(Number(count)).toBeLessThan(Number(ALL))
  await go.click()
  await expect(page).toHaveURL(/tab=ads/)
  await expect(page).toHaveURL(/role=data_engineer/)
  await expect(page).toHaveURL(/place=Stockholm/)
  await expect(page.locator('.jm-ed-count, .mm-total').first()).toContainText(
    count,
  )
  await page.goBack()
  for (const name of ['Data engineering', 'Stockholm'])
    await expect(match.getByRole('button', { name })).toHaveAttribute(
      'aria-pressed',
      'true',
    )
  await page.reload()
  await expect(go).toContainText(count)
  await match.getByRole('button', { name: 'Clear' }).click()
  await expect(go).toContainText(ALL)
})

test('a choice with no job says so and offers no empty page', async ({
  page,
}) => {
  await open(page)
  const match = section(page, 'Find your place in the market.')
  // Every pixel the wall has painted, once it has stopped moving.
  const painted = () =>
    page.locator('.ov-pinned canvas').evaluate((el) => {
      const c = el as HTMLCanvasElement
      return c
        .getContext('2d')!
        .getImageData(0, 0, c.width, c.height)
        .data.some((v) => v > 0)
    })
  await match.scrollIntoViewIfNeeded()
  await expect.poll(painted).toBe(true)
  await match.getByRole('button', { name: 'Cybersecurity' }).click()
  await expect.poll(painted).toBe(false)
  await expect(match).toContainText('No open job matches all three.')
  await expect(match.getByRole('button', { name: /^Explore/ })).toHaveCount(0)
})

test('looking around does not change what is saved', async ({ page }) => {
  await prefs(page, { role: 'bi_developer', stack: ['SQL'], setup: 'done' })
  await open(page)
  const saved = () =>
    page.evaluate(() => localStorage.getItem('job-assistant-preferences'))
  const before = await saved()
  await section(page, 'Find your place in the market.')
    .getByRole('button', { name: 'Senior' })
    .click()
  await expect(page).toHaveURL(/level=/)
  expect(await saved()).toBe(before)
})

test('the contract, its supplier and the related job open inside the site @mobile', async ({
  page,
}) => {
  await open(page)
  const upcoming = section(page, 'See beyond today’s job ads.')
  await expect(upcoming).toContainText('Ny webbplats')
  await expect(upcoming).toContainText('Its open jobs that also name dbt')
  await expect(upcoming).toContainText(
    'The ads don’t say that they belong to the contract.',
  )
  await expect(upcoming.locator('a[href^="http"]')).toHaveCount(0)
  const view = upcoming.getByRole('button', { name: 'View contract' })
  await view.click()
  await expect(page).toHaveURL(/item=contract/)
  await expect.poll(() => page.evaluate(() => scrollY)).toBe(0)
  await page.goBack()
  await expect(view).toBeFocused()
  await expect(view).toBeInViewport()
  await upcoming.getByRole('button', { name: 'Explore employer' }).click()
  await expect(page).toHaveURL(/org=5560000001/)
  await page.goBack()
  await upcoming.locator('.ov-related button').first().click()
  await expect(page).toHaveURL(/ad=1\d{3}/)
})

test('the other ways in lead where they say @mobile', async ({ page }) => {
  await open(page)
  const ways: [string, string, RegExp][] = [
    ['More than one job board.', 'Explore all jobs', /tab=ads/],
    ['See how well you fit.', 'Match my CV', /tab=profile/],
    [
      'See beyond today’s job ads.',
      'Explore upcoming opportunities',
      /tab=upcoming/,
    ],
    ['Know who’s hiring.', 'Explore employers', /tab=employers/],
  ]
  for (const [where, name, url] of ways) {
    await section(page, where).getByRole('button', { name }).click()
    await expect(page).toHaveURL(url)
    await page.goBack()
    await expect(page.locator('#ov-title')).toBeAttached()
  }
  await page.getByRole('link', { name: 'Explore Data Platform' }).click()
  await expect(page).toHaveURL(/#platform/)
})

test('the CV example is labelled as made up and shows what is missing', async ({
  page,
}) => {
  await open(page)
  const cv = section(page, 'See how well you fit.')
  await expect(cv).toContainText('Example with a made-up profile')
  await expect(cv.locator('.ov-fit dd').nth(0)).toHaveText('Python, SQL')
  await expect(cv.locator('.ov-fit dd').nth(1)).toHaveText('Kafka')
})

test('someone with saved choices is welcomed back, with the introduction in reach @mobile', async ({
  page,
}) => {
  await prefs(page, { place: 'Stockholm', stack: ['SQL'], setup: 'done' })
  await open(page)
  await expect(page.locator('#ov-title')).toHaveText('Welcome back.')
  await expect(page.locator('.ov-stats')).toContainText('new for you')
  await page.getByRole('button', { name: 'What jobBricks does' }).click()
  await expect(page.locator('#ov-sources')).toBeInViewport()
  const count = (await page.locator('.ov-stats dd').first().textContent())!
  await page.getByRole('button', { name: 'View new matches' }).click()
  await expect(page).toHaveURL(/view=new/)
  await expect(page).toHaveURL(/place=Stockholm/)
  await expect
    .poll(async () => {
      const days = await page.getByText(/^\d+ jobs?$/).allTextContents()
      return days.reduce((sum, t) => sum + parseInt(t), 0)
    })
    .toBe(Number(count))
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
  await expect(page.locator('#ov-hood')).toBeAttached()
  await expect(page.locator('.ov-stats')).toHaveCount(0)
  o.fail = {}
  await page.getByRole('button', { name: 'Try again' }).click()
  await expect(page.locator('.ov-stats')).toContainText(ALL)
})

test('a missing employer or contract file takes only its own section away', async ({
  page,
}) => {
  await open(page, { market: { organisations: 404, employers: 404 } })
  await expect(page.locator('.ov-stats')).toContainText('open tech jobs')
  await expect(page.locator('#ov-match')).toBeVisible()
  await expect(page.locator('#ov-upcoming, #ov-employers')).toHaveCount(0)
  await expect(page.locator('.ov-stats')).not.toContainText('contracts')
  // The jobs of the career pages are missing too, so nothing is compared by source.
  await expect(page.locator('.ov-hero')).toContainText(
    'Some sources could not be loaded',
  )
  await expect(page.locator('.ov-stats')).not.toContainText('Platsbanken')
  await expect(page.locator('#ov-sources')).toHaveCount(0)
})

test('a release without a related contract shows the section without an example', async ({
  page,
}) => {
  await open(page, {}, jobAssistantFixture())
  await expect(page.locator('#ov-upcoming')).toBeAttached()
  await expect(page.locator('.ov-chain')).toHaveCount(0)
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
  await expect(page.locator('#ov-title')).toHaveText(
    'Hitta jobb.Se vad som väntar.',
  )
  await expect(page.locator('.ov-stats')).toContainText('öppna techjobb')
  await noOverflow(page)
})

test('no width from 320 to 768 scrolls sideways', async ({ page }) => {
  await open(page)
  await expect(page.locator('#ov-match')).toBeAttached()
  for (const width of [320, 360, 390, 430, 768]) {
    await page.setViewportSize({ width, height: 844 })
    await noOverflow(page)
  }
})

test('all jobs means all of them on a phone with saved choices @mobile-only', async ({
  page,
  isMobile,
}) => {
  test.skip(!isMobile, 'saved choices narrow the map only on a phone')
  await prefs(page, { role: 'bi_developer', setup: 'done' })
  await open(page)
  await section(page, 'More than one job board.')
    .getByRole('button', { name: 'Explore all jobs' })
    .click()
  await expect(page).toHaveURL(/all=1/)
  await expect(page.locator('.mm-total').first()).toContainText(ALL)
})

test('the language button changes the page in place', async ({ page }) => {
  await open(page)
  await page.getByRole('button', { name: 'Svenska' }).click()
  await expect(page.locator('#ov-title')).toContainText('Hitta jobb.')
})
