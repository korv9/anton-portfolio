/**
 * Sprint 3.10: the map below 960 px. Quick Setup, saved choices against addresses, the filter bar,
 * the group bricks and the way back. Every count is compared with the ads behind it.
 */
import type { Page } from '@playwright/test'
import { test, expect } from './test'
import { board as openBoard, type Options } from './job-board-helpers'
import { jobAssistantFixture } from './fixtures/job-assistant'

/** The shared fixture with every seniority, and enough employers to scroll. */
const levels = [
  { junior: true },
  { years_min: 4, years_max: 6 },
  { senior: true, years_min: 8 },
  {},
]
function varied() {
  const f = jobAssistantFixture()
  f.ads.ads.forEach((a, i) => {
    if (i >= 6) a.employer = `Arbetsgivaren ${i} med ett mycket långt namn AB`
    Object.assign(f.features.facts[a.id], levels[i % 4])
  })
  return f
}
const board = (page: Page, hash: string, o?: Options) =>
  openBoard(page, hash, varied(), o)

const KEY = 'job-assistant-preferences'
const MAP = '#jobbricks?tab=ads'
const saved = (page: Page) =>
  page.evaluate((k) => JSON.parse(localStorage.getItem(k) ?? 'null'), KEY)
const save = (page: Page, value: unknown) =>
  page.addInitScript(
    ([k, v]) => localStorage.getItem(k) ?? localStorage.setItem(k, v),
    [KEY, typeof value === 'string' ? value : JSON.stringify(value)] as const,
  )
const setup = (page: Page) =>
  page.getByRole('region', { name: 'What are you looking for?' })
const total = async (page: Page) => {
  await expect(page.locator('.mm-total [role="status"]')).toHaveText(/\d/)
  return Number(
    (await page.locator('.mm-total [role="status"]').textContent())!.replace(
      /\D/g,
      '',
    ),
  )
}
const groupCounts = (page: Page) =>
  page
    .locator('.mm-group')
    .evaluateAll((all) =>
      all.map((g) => Number((g as HTMLElement).dataset.groupCount)),
    )
const sum = (n: number[]) => n.reduce((a, b) => a + b, 0)
const allCards = async (page: Page) => {
  while (await page.locator('.mm-more').count())
    await page.locator('.mm-more').click()
  return page.locator('.mm-jobs > li').count()
}

test.use({ viewport: { width: 390, height: 844 } })

test('Quick Setup is optional, saves the answers and shows the jobs it counted', async ({
  page,
}) => {
  await board(page, MAP)
  await expect(setup(page)).toBeVisible()
  // Exploring does not wait for an answer.
  await expect(page.locator('.mm-group').first()).toBeVisible()
  await setup(page).getByRole('button', { name: 'Data Engineer' }).click()
  await setup(page).getByRole('button', { name: 'Junior' }).click()
  await expect(
    setup(page).getByRole('checkbox', { name: /state no level/ }),
  ).toBeChecked()
  const show = setup(page).getByRole('button', { name: /^Show \d+ matching/ })
  const promised = Number((await show.textContent())!.replace(/\D/g, ''))
  await show.click()
  await expect(setup(page)).toBeHidden()
  await expect.poll(() => total(page)).toBe(promised)
  expect(await allCards(page)).toBe(promised)
  expect(await saved(page)).toMatchObject({
    role: 'data_engineer',
    level: 'early_career,unspecified',
    setup: 'done',
  })

  // A new visit to the bare tab opens with the same choices.
  await page.goto('about:blank')
  await page.goto('/' + MAP)
  await expect(page).toHaveURL(/role=data_engineer/)
  await expect.poll(() => total(page)).toBe(promised)

  // Editing starts from the saved answers and replaces them.
  await page.getByRole('button', { name: 'Edit my choices' }).click()
  await expect(
    setup(page).getByRole('button', { name: 'Data Engineer' }),
  ).toHaveAttribute('aria-pressed', 'true')
  await setup(page).getByRole('button', { name: 'All levels' }).click()
  await setup(page)
    .getByRole('button', { name: /^Show \d+ matching/ })
    .click()
  expect((await saved(page)).level).toBe('')

  await page.getByRole('button', { name: 'Edit my choices' }).click()
  await setup(page).getByRole('button', { name: 'Clear saved choices' }).click()
  expect((await saved(page)).role).toBe('')
  await expect(page).not.toHaveURL(/role=/)
})

test('skipping Quick Setup shows everything and is remembered', async ({
  page,
}) => {
  await board(page, MAP)
  await page.getByRole('button', { name: 'Skip · Show everything' }).click()
  await expect(setup(page)).toBeHidden()
  expect(sum(await groupCounts(page))).toBe(await total(page))
  await page.reload()
  await expect(page.locator('.mm-group').first()).toBeVisible()
  await expect(setup(page)).toBeHidden()
})

test('an address with filters wins over the saved choices and leaves them alone', async ({
  page,
}) => {
  await save(page, { role: 'data_engineer', stack: ['Python'], setup: 'done' })
  await board(page, `${MAP}&level=senior`)
  await expect(page.locator('.mm-group').first()).toBeVisible()
  await expect(page).toHaveURL(/#jobbricks\?tab=ads&level=senior$/)
  expect(await saved(page)).toMatchObject({ role: 'data_engineer' })
  expect((await saved(page)).level ?? '').toBe('')
  await page.getByRole('button', { name: 'Filters' }).click()
  await page.getByRole('button', { name: 'Use my saved choices' }).click()
  await expect(page).toHaveURL(/role=data_engineer/)
  await expect(page).not.toHaveURL(/level=/)
})

test('clearing the saved filters is kept on refresh, and they can be changed on purpose', async ({
  page,
}) => {
  await save(page, { role: 'data_engineer', setup: 'done' })
  await board(page, MAP)
  await expect(page).toHaveURL(/role=data_engineer/)
  await expect.poll(() => total(page)).toBeLessThan(30)
  const narrow = await total(page)
  await page.getByRole('button', { name: 'Remove Data Engineer' }).click()
  await expect.poll(() => total(page)).toBeGreaterThan(narrow)
  await page.reload()
  await expect.poll(() => total(page)).toBeGreaterThan(narrow)
  expect((await saved(page)).role).toBe('data_engineer')

  await page.getByRole('button', { name: /^Level/ }).click()
  await page.getByRole('checkbox', { name: /^Senior/ }).check()
  await page.keyboard.press('Escape')
  await page.getByRole('button', { name: 'Filters' }).click()
  await page.getByRole('button', { name: 'Save as my choices' }).click()
  expect(await saved(page)).toMatchObject({ role: '', level: 'senior' })
})

for (const [name, value] of [
  ['corrupted', '{not json'],
  ['older', { stack: ['Python'], place: 'Stockholm' }],
] as const)
  test(`${name} saved preferences still open the map`, async ({ page }) => {
    await save(page, value)
    await board(page, MAP)
    await expect(page.locator('.mm-group').first()).toBeVisible()
  })

test('blocked storage still opens the map', async ({ page }) => {
  await page.addInitScript(() =>
    Object.defineProperty(window, 'localStorage', {
      get: () => {
        throw new DOMException('denied', 'SecurityError')
      },
    }),
  )
  await board(page, MAP)
  await page.getByRole('button', { name: 'Skip · Show everything' }).click()
  await expect(page.locator('.mm-group').first()).toBeVisible()
  await expect(setup(page)).toBeHidden()
})

for (const dim of [
  'role',
  'employer',
  'place',
  'industry',
  'seniority',
  'match',
])
  test(`groups by ${dim} hold every filtered ad once`, async ({ page }) => {
    await board(page, `${MAP}&stack=Python,SQL&group=${dim}`)
    await expect(page.locator('.mm-group').first()).toBeVisible()
    const all = await total(page)
    while (await page.locator('.mm-more').count())
      await page.locator('.mm-more').click()
    expect(sum(await groupCounts(page))).toBe(all)
    const first = page.locator('.mm-group').first()
    const count = Number(await first.getAttribute('data-group-count'))
    await first.click()
    await expect(page.locator('.mm-head')).toContainText(String(count))
    expect(await allCards(page)).toBe(count)
  })

test('Map and List keep the same jobs, filters and way back', async ({
  page,
}) => {
  await board(page, `${MAP}&all=1`)
  await page.getByRole('button', { name: /^Level/ }).click()
  await page.getByRole('checkbox', { name: /^Senior/ }).check()
  await page.keyboard.press('Escape')
  const all = await total(page)
  expect(sum(await groupCounts(page))).toBe(all)
  const entries = await page.evaluate(() => history.length)
  await page.getByRole('button', { name: 'List', exact: true }).click()
  expect(await total(page)).toBe(all)
  expect(await allCards(page)).toBe(all)
  await page.getByRole('button', { name: 'Map', exact: true }).click()
  // Filters and views replace the address; only opening something adds a step.
  expect(await page.evaluate(() => history.length)).toBe(entries)

  const group = page.locator('.mm-group').first()
  const name = (await group.locator('.mm-group-name').textContent())!
  await group.click()
  await expect(page.locator('.mm-head h2')).toContainText(name)
  await page.reload()
  await expect(page.locator('.mm-head h2')).toContainText(name)
  await page.locator('.mm-jobs a').first().click()
  await expect(page).toHaveURL(/ad=/)
  await expect(page.locator('.ja-detail')).toBeVisible()
  await page.goBack()
  await expect(page.locator('.mm-head h2')).toContainText(name)
  await page.getByRole('button', { name: /All groups/ }).click()
  await expect(page.locator('.mm-group').first()).toBeVisible()
  await expect(page).toHaveURL(/level=senior/)
})

test('Back restores the scroll position of the groups', async ({ page }) => {
  await page.setViewportSize({ width: 390, height: 400 })
  await board(page, `${MAP}&all=1&group=employer`)
  const group = page.locator('.mm-group').nth(6)
  await group.scrollIntoViewIfNeeded()
  const at = await page.evaluate(() => scrollY)
  expect(at).toBeGreaterThan(0)
  await group.click()
  await expect(page.locator('.mm-head')).toBeVisible()
  expect(await page.evaluate(() => scrollY)).toBe(0)
  await page.goBack()
  await expect(group).toBeVisible()
  await expect
    .poll(() => page.evaluate(() => Math.round(scrollY)))
    .toBe(Math.round(at))
})

test('a shared group opens directly and Back stays inside the site', async ({
  page,
}) => {
  await board(page, `${MAP}&group=seniority&focus=senior`)
  await expect(page.locator('.mm-head h2')).toContainText('Senior')
  await expect(setup(page)).toBeHidden()
  await page.getByRole('button', { name: /All groups/ }).click()
  await expect(page.locator('.mm-group').first()).toBeVisible()
})

test('no match says so and can be undone, and a failed download is an error', async ({
  page,
}) => {
  await board(page, `${MAP}&q=zzzznothing`)
  await expect(page.getByText('No jobs match these filters.')).toBeVisible()
  await page.getByRole('button', { name: 'Clear all' }).first().click()
  await expect(page.locator('.mm-group').first()).toBeVisible()

  await page.goto('about:blank')
  await board(page, MAP, { fail: { ads: 503 } })
  await expect(page.locator('.ja-empty')).toBeVisible()
  await expect(page.getByText('No jobs match')).toHaveCount(0)
})

test('Quick Setup and the newest jobs are usable while the full data loads', async ({
  page,
}) => {
  let release = () => {}
  const held = new Promise<void>((r) => (release = r))
  await board(page, '#jobbricks')
  await page.goto('about:blank')
  await page.route('**/job-assistant/ads.json', async (route) => {
    await held
    await route.fallback()
  })
  await page.route('**/job-assistant/preview.json', (route) =>
    route.fulfill({
      json: {
        schema_version: 1,
        generated_at: '2026-12-23T00:00:00Z',
        ads: [
          {
            id: 'p1',
            headline: 'Data Engineer to Exempel',
            employer: 'Exempel AB',
            municipality: 'Stockholm',
            region: 'Stockholms län',
            occupation: null,
            published: '2026-12-22T08:00:00',
          },
        ],
      },
    }),
  )
  await page.goto('/' + MAP)
  await expect(page.getByText('Data Engineer to Exempel')).toBeVisible()
  await expect(
    page.getByText('The first jobs. Loading the rest…'),
  ).toBeVisible()
  await setup(page).getByRole('button', { name: 'Data Engineer' }).click()
  // No number before every ad is here.
  await expect(
    setup(page).getByRole('button', { name: 'Show matching jobs' }),
  ).toBeVisible()
  release()
  await expect(
    setup(page).getByRole('button', { name: /^Show \d+ matching/ }),
  ).toBeVisible()
  await expect(page.getByText('Data Engineer to Exempel')).toBeHidden()
  await expect(
    setup(page).getByRole('button', { name: 'Data Engineer' }),
  ).toHaveAttribute('aria-pressed', 'true')
})

for (const [width, height] of [
  [320, 568],
  [430, 932],
  [768, 1024],
])
  test(`nothing sticks out at ${width} px, in Swedish too`, async ({
    page,
  }) => {
    await page.setViewportSize({ width, height })
    await page.addInitScript(() =>
      localStorage.setItem('anton-portfolio-language', 'sv'),
    )
    await board(page, MAP)
    const overflow = () =>
      page.evaluate(() => document.documentElement.scrollWidth - innerWidth)
    await expect(page.locator('.mm-group').first()).toBeVisible()
    await page.getByRole('button', { name: 'Fler roller' }).click()
    expect(await overflow()).toBeLessThanOrEqual(0)
    await page.getByRole('button', { name: /Hoppa över/ }).click()
    for (const name of [/^Roll/, /^Nivå/, /^Ort/, 'Meny']) {
      await page.getByRole('button', { name }).click()
      const open = page.locator('.dropdown-panel:popover-open')
      const box = (await open.boundingBox())!
      expect(box.x).toBeGreaterThanOrEqual(0)
      expect(box.x + box.width).toBeLessThanOrEqual(width)
      expect(box.y + box.height).toBeLessThanOrEqual(height)
      await page.keyboard.press('Escape')
      await expect(open).toHaveCount(0)
    }
    await page.getByRole('button', { name: 'Lista', exact: true }).click()
    await expect(page.locator('.mm-jobs > li').first()).toBeVisible()
    expect(await overflow()).toBeLessThanOrEqual(0)
  })

test('a wide screen keeps the canvas map without the phone controls', async ({
  page,
}) => {
  await page.setViewportSize({ width: 1440, height: 900 })
  await board(page, MAP)
  await expect(page.locator('canvas').first()).toBeVisible()
  await expect(page.locator('.jm-editorial-rail')).toBeVisible()
  await expect(page.locator('.mm')).toHaveCount(0)
})

test('saved choices apply when the map is reached from Overview with a saved stack', async ({
  page,
}) => {
  await save(page, { role: 'data_engineer', stack: ['SQL'], setup: 'done' })
  await openBoard(page, '#jobbricks', varied())
  await page.getByRole('button', { name: 'Menu', exact: true }).click()
  await page.locator('.site-menu').getByText('Map', { exact: true }).click()
  await expect(page).toHaveURL(/role=data_engineer/)
})

test('a group shared from the wide map without its dimension opens', async ({
  page,
}) => {
  await board(page, `${MAP}&focus=__none__`)
  await expect(page.locator('.mm-head h2')).toBeVisible()
  await expect(page.locator('.mm-jobs > li').first()).toBeVisible()
})

test('no count is shown before the employer files are in', async ({ page }) => {
  let release = () => {}
  const held = new Promise<void>((r) => (release = r))
  await board(page, '#jobbricks')
  await page.goto('about:blank')
  await page.route('**/job-assistant/organisations.json', async (route) => {
    await held
    await route.fallback()
  })
  await page.goto(`/${MAP}&all=1`)
  await expect(page.locator('.mm-jobs > li').first()).toBeVisible()
  await expect(page.locator('.mm-total [role="status"]')).toHaveText('')
  await expect(page.locator('.mm-group, .dropdown-count')).toHaveCount(0)
  release()
  await expect(page.locator('.mm-group').first()).toBeVisible()
  await expect(page.locator('.dropdown-count').first()).toBeAttached()
})

test('typing with pauses keeps every character', async ({ page }) => {
  await board(page, `${MAP}&all=1`)
  await page.getByRole('button', { name: 'Filters' }).click()
  const box = page.getByRole('searchbox', { name: 'Search jobs' })
  await box.pressSequentially('data ')
  await expect(page).toHaveURL(/q=data/)
  await page.waitForTimeout(300)
  await box.pressSequentially('engineer')
  await expect(box).toHaveValue('data engineer')
  await expect(page).toHaveURL(/q=data(\+|%20)engineer/)
})

test('counts beside a choice are what choosing it gives', async ({ page }) => {
  await board(page, `${MAP}&pub=7`)
  await page.getByRole('button', { name: /^Role/ }).click()
  const choice = page.locator('label', { hasText: 'Data Engineer' })
  const promised = Number(await choice.locator('.dropdown-count').textContent())
  await choice.click()
  await expect.poll(() => total(page)).toBe(promised)
})

test('opening a group moves focus to its title and Back to its brick', async ({
  page,
}) => {
  await board(page, `${MAP}&all=1`)
  const group = page.locator('.mm-group').nth(1)
  await group.click()
  await expect(page.locator('.mm-head h2')).toBeFocused()
  await page.goBack()
  await expect(group).toBeFocused()
})
