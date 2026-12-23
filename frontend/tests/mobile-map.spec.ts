/**
 * jobBricks below 960 px: My choices, saved choices against addresses, the colour key, the groups
 * and their jobs, New jobs and the way back. Every count is compared with the ads behind it.
 */
import type { Page } from '@playwright/test'
import { test, expect } from './test'
import { board as openBoard, type Options } from './job-board-helpers'
import { jobAssistantFixture } from './fixtures/job-assistant'

/** The shared fixture with every seniority, and enough employers to scroll. */
const levels = [
  { junior: true, experience_level: 'junior' },
  { years_min: 4, years_max: 6, experience_level: 'mid' },
  { senior: true, years_min: 8, experience_level: 'senior' },
  {},
] as const
function varied() {
  const f = jobAssistantFixture()
  f.ads.ads.forEach((a, i) => {
    if (i >= 6) a.employer = `Arbetsgivaren ${i} med ett mycket långt namn AB`
    Object.assign(f.features.facts[a.id], levels[i % 4])
  })
  return f
}
const today = () =>
  new Intl.DateTimeFormat('sv-SE', { timeZone: 'Europe/Stockholm' }).format()
function sameDay() {
  const f = varied()
  for (const a of f.ads.ads)
    Object.assign(a, { published: today(), first_seen: today() })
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
const setup = (page: Page, name = 'My choices') =>
  page.getByRole('region', { name })
const head = (page: Page) => page.locator('.mm-setup-head')
/** Unfolds a row of My choices or of the panel and picks an answer. */
const pick = async (page: Page, row: string, answer: string | RegExp) => {
  const root = (await page.locator('.mm-panel[open]').count())
    ? page.locator('.mm-panel')
    : setup(page)
  const button = root.locator('.mm-choice > button', { hasText: row }).first()
  if ((await button.getAttribute('aria-expanded')) !== 'true')
    await button.click()
  await root.locator('.mm-option', { hasText: answer }).first().click()
}
const legend = (page: Page, name: string) =>
  page.locator('.mm-legend button', { hasText: name })
const tab = (page: Page, name: string) =>
  page.locator('.mm-tabs').getByRole('button', { name })
/** A changed filter reaches the address first and the counts after it. */
const settled = async (page: Page) => {
  await page.evaluate(
    () => new Promise((r) => requestAnimationFrame(() => setTimeout(r, 50))),
  )
  await expect(page.locator('.ja[data-filtering]')).toHaveCount(0)
}
const total = async (page: Page) => {
  await settled(page)
  await expect(page.locator('.mm-total')).toHaveText(/\d/)
  return Number(
    (await page.locator('.mm-total').textContent())!.replace(/\D/g, ''),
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

test('My choices are optional, saved by the action and kept as one line', async ({
  page,
}) => {
  await board(page, MAP)
  await expect(setup(page).locator('.mm-choice')).toHaveCount(3)
  // Exploring does not wait for an answer.
  await expect(page.locator('.mm-group').first()).toBeVisible()
  await pick(page, 'Role', 'Data Engineer')
  await pick(page, 'Level', 'Junior')
  await pick(page, 'Level', 'Not stated')
  const show = setup(page).getByRole('button', { name: /^Show \d+ jobs?/ })
  await settled(page)
  const promised = Number((await show.textContent())!.replace(/\D/g, ''))
  // Nothing is saved until the reader says so.
  expect((await saved(page))?.role ?? '').toBe('')
  await show.click()
  await expect(setup(page).locator('.mm-choice')).toHaveCount(0)
  await expect(head(page)).toContainText('Data Engineer · Junior, Not stated')
  expect(await total(page)).toBe(promised)
  expect(await saved(page)).toMatchObject({
    role: 'data_engineer',
    level: 'early_career,unspecified',
    setup: 'done',
  })

  // A new visit to the bare tab opens with the same choices, folded.
  await page.goto('about:blank')
  await page.goto('/' + MAP)
  await expect(page).toHaveURL(/role=data_engineer/)
  await expect.poll(() => total(page)).toBe(promised)
  await expect(setup(page).locator('.mm-choice')).toHaveCount(0)

  // Editing starts from the saved answers and replaces them.
  await head(page).click()
  await pick(page, 'Level', 'All levels')
  expect((await saved(page)).level).toBe('early_career,unspecified')
  await setup(page).locator('.mm-go').click()
  expect((await saved(page)).level).toBe('')

  // Resetting is an edit like any other.
  await head(page).click()
  await setup(page).getByRole('button', { name: 'Clear' }).click()
  await expect(page).not.toHaveURL(/role=/)
  await setup(page).locator('.mm-go').click()
  expect((await saved(page)).role).toBe('')
  await expect(head(page)).toHaveText('My choices')
})

test('passing over My choices shows everything and is remembered', async ({
  page,
}) => {
  await board(page, MAP)
  await page.getByRole('button', { name: 'Not now' }).click()
  await expect(setup(page).locator('.mm-choice')).toHaveCount(0)
  expect(sum(await groupCounts(page))).toBe(await total(page))
  await page.reload()
  await expect(page.locator('.mm-group').first()).toBeVisible()
  await expect(setup(page).locator('.mm-choice')).toHaveCount(0)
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
  await head(page).click()
  await pick(page, 'Role', 'All roles')
  await expect.poll(() => total(page)).toBeGreaterThan(narrow)
  await page.reload()
  await expect.poll(() => total(page)).toBeGreaterThan(narrow)
  expect((await saved(page)).role).toBe('data_engineer')

  await legend(page, 'Senior').click()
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
  await page.getByRole('button', { name: 'Not now' }).click()
  await expect(page.locator('.mm-group').first()).toBeVisible()
  await expect(setup(page).locator('.mm-choice')).toHaveCount(0)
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
    await expect(page.locator('.mm-group-jobs .mm-job')).toHaveCount(
      Math.min(5, count),
    )
    if (count > 5) {
      await page.getByRole('button', { name: `Show all ${count} jobs` }).click()
      await expect(page.locator('.mm-head')).toContainText(String(count))
      expect(await allCards(page)).toBe(count)
    }
  })

test('Map and List keep the same jobs, filters and way back', async ({
  page,
}) => {
  await board(page, `${MAP}&all=1`)
  await legend(page, 'Senior').click()
  const all = await total(page)
  expect(sum(await groupCounts(page))).toBe(all)
  const entries = await page.evaluate(() => history.length)
  await tab(page, 'List').click()
  await expect(tab(page, 'List')).toHaveAttribute('aria-current', 'page')
  expect(await total(page)).toBe(all)
  expect(await allCards(page)).toBe(all)
  await tab(page, 'Map').click()
  // Filters and views replace the address; only opening something adds a step.
  expect(await page.evaluate(() => history.length)).toBe(entries)
  await expect(page).toHaveURL(/level=senior/)
})

test('the colour key filters on several levels and follows the other filters', async ({
  page,
}) => {
  await board(page, `${MAP}&all=1`)
  const all = await total(page)
  await legend(page, 'Senior').click()
  const senior = await total(page)
  await legend(page, 'Junior').click()
  await expect(legend(page, 'Junior')).toHaveAttribute('aria-pressed', 'true')
  await expect(legend(page, 'Mid')).toHaveAttribute('aria-pressed', 'false')
  expect(await total(page)).toBeGreaterThan(senior)
  await expect(page).toHaveURL(/level=senior(,|%2C)early_career/)
  await expect(head(page)).toContainText('Senior, Junior')
  await head(page).click()
  await pick(page, 'Level', 'Senior')
  await expect(legend(page, 'Senior')).toHaveAttribute('aria-pressed', 'false')
  await legend(page, 'Junior').press('Enter')
  expect(await total(page)).toBe(all)
  // It stays usable, and undoable, when nothing is left.
  await page.goto('about:blank')
  await board(page, `${MAP}&q=zzzznothing&level=mid`)
  await expect(legend(page, 'Mid')).toHaveAttribute('aria-pressed', 'true')
  await legend(page, 'Mid').click()
  await expect(page).not.toHaveURL(/level=/)
})

test('new graduates are a filter beside the level, on phone and wide screens', async ({
  page,
}) => {
  const f = varied()
  const ids = f.ads.ads.map((a) => a.id)
  // A mid-level job and one without a level welcome new graduates; the junior jobs do not say so.
  for (const id of [ids[1], ids[3]])
    Object.assign(f.features.facts[id], {
      graduate: true,
      graduate_quote: 'nyexaminerad',
    })
  await openBoard(page, `${MAP}&all=1`, f)
  await head(page).click()
  await pick(page, 'Level', 'Only open to new graduates')
  await expect(page).toHaveURL(/graduate=1/)
  await expect(page).not.toHaveURL(/level=/)
  const open = await total(page)
  expect(open).toBeGreaterThan(0)
  await pick(page, 'Level', 'Mid')
  expect(await total(page)).toBeLessThan(open)
  await page.setViewportSize({ width: 1440, height: 900 })
  const wide = page
    .locator('.jm-editorial-rail')
    .getByRole('button', { name: 'Open to new graduates' })
  await expect(wide).toHaveAttribute('aria-pressed', 'true')
  await wide.click()
  await expect(page).not.toHaveURL(/graduate=/)
})

test('a group unfolds in place, and Back from an ad or the whole group restores it', async ({
  page,
}) => {
  await page.setViewportSize({ width: 390, height: 500 })
  await board(page, `${MAP}&all=1&group=seniority`)
  const group = page.locator('.mm-group').nth(1)
  const name = (await group.locator('.mm-group-name').textContent())!.trim()
  const count = await group.getAttribute('data-group-count')
  await group.click()
  await expect(group).toHaveAttribute('aria-expanded', 'true')
  const ad = page.locator('.mm-group-jobs .mm-job a').nth(3)
  await ad.scrollIntoViewIfNeeded()
  const at = await page.evaluate(() => Math.round(scrollY))
  expect(at).toBeGreaterThan(0)
  await ad.click()
  await expect(page.locator('.ja-detail')).toBeVisible()
  await page.goBack()
  await expect(group).toHaveAttribute('aria-expanded', 'true')
  await expect(ad).toBeFocused()
  await expect.poll(() => page.evaluate(() => Math.round(scrollY))).toBe(at)

  const every = page.getByRole('button', { name: `Show all ${count} jobs` })
  await every.scrollIntoViewIfNeeded()
  const below = await page.evaluate(() => Math.round(scrollY))
  await every.click()
  await expect(page.locator('.mm-head h2')).toBeFocused()
  await expect.poll(() => page.evaluate(() => scrollY)).toBe(0)
  await page.reload()
  await expect(page.locator('.mm-head h2')).toContainText(count!)
  await page.goBack()
  await expect(group).toHaveAttribute('aria-expanded', 'true')
  await expect(group.locator('.mm-group-name')).toHaveText(name)
  expect(below).toBeGreaterThan(0)
  await group.click()
  await expect(page.locator('.mm-group-jobs')).toHaveCount(0)
  await expect(page).not.toHaveURL(/open=/)
})

test('an employer group tells matching jobs from all open ones and leads to its profile', async ({
  page,
}) => {
  await board(page, `${MAP}&all=1&group=employer`)
  const group = page.locator('.mm-group[data-group-key="5560000001"]')
  const all = Number(await group.getAttribute('data-group-count'))
  await legend(page, 'Senior').click()
  await expect(group).not.toHaveAttribute('data-group-count', String(all))
  await group.click()
  const some = await group.getAttribute('data-group-count')
  await expect(page.locator('.mm-group-jobs')).toContainText(
    `${some} match your filters, ${all} open in total`,
  )
  await page.getByRole('button', { name: 'Employer profile' }).click()
  await expect(page).toHaveURL(/tab=employers&org=5560000001/)
  await page.goBack()
  await expect(group).toHaveAttribute('aria-expanded', 'true')
})

test('an employer with a separator in its name unfolds', async ({ page }) => {
  const f = varied()
  Object.assign(f.ads.ads[7], { employer: 'SEB | Exempel' })
  await openBoard(page, `${MAP}&all=1&group=employer`, f)
  const group = page.locator('.mm-group', { hasText: 'SEB | Exempel' })
  await group.click()
  await expect(group).toHaveAttribute('aria-expanded', 'true')
  await page.reload()
  await expect(group).toHaveAttribute('aria-expanded', 'true')
  await group.click()
  await expect(group).toHaveAttribute('aria-expanded', 'false')
})

test('focus stays near when the control that was used disappears', async ({
  page,
}) => {
  await board(page, MAP)
  // By keyboard: Safari gives no button focus on a click.
  const row = setup(page).locator('.mm-choice > button', {
    hasText: 'Location',
  })
  await row.press('Enter')
  await setup(page)
    .locator('.mm-option', { hasText: 'Stockholm' })
    .first()
    .press('Enter')
  await expect(row).toBeFocused()
  await setup(page).locator('.mm-go').press('Enter')
  await expect(head(page)).toBeFocused()

  await page.goto('/#jobbricks?tab=employers')
  await page.getByRole('button', { name: 'Filters' }).press('Enter')
  await expect(page.getByRole('button', { name: 'Hide' })).toBeFocused()
  await page.keyboard.press('Escape')
  await expect(page.getByRole('button', { name: 'Filters' })).toBeFocused()
  const line = page.locator('.mm-group').first()
  await line.click()
  await page.getByRole('button', { name: 'Employer profile' }).press('Enter')
  await expect(page.locator('.ja-back-inline')).toBeFocused()
  await page.goBack()
  await expect(line).toHaveAttribute('aria-expanded', 'true')
  await expect(line).toBeFocused()
  // Unfolding an employer is no filter choice, so the saved ones still apply to the map.
  await expect(page).not.toHaveURL(/all=1/)
})

test('a shared group opens directly and Back stays inside the site', async ({
  page,
}) => {
  await board(page, `${MAP}&group=seniority&focus=senior`)
  await expect(page.locator('.mm-head h2')).toContainText('Senior')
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

test('My choices and the newest jobs are usable while the full data loads', async ({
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
  await pick(page, 'Role', 'Data Engineer')
  // No number before every ad is here.
  await expect(
    setup(page).getByRole('button', { name: 'Show jobs', exact: true }),
  ).toBeVisible()
  release()
  await expect(
    setup(page).getByRole('button', { name: /^Show \d+ jobs?/ }),
  ).toBeVisible()
  await expect(page.getByText('Data Engineer to Exempel')).toBeHidden()
  await expect(
    setup(page).locator('.mm-option', { hasText: 'Data Engineer' }),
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
    await setup(page, 'Mina val').locator('.mm-choice > button').first().click()
    await page.getByRole('button', { name: 'Fler roller' }).click()
    expect(await overflow()).toBeLessThanOrEqual(0)
    await page.getByRole('button', { name: 'Inte nu' }).click()
    for (const button of [
      page.locator('.mm-bar .mm-menu'),
      page.getByRole('button', { name: 'Meny', exact: true }),
    ]) {
      await button.click()
      const open = page.locator('.dropdown-panel:popover-open')
      const box = (await open.boundingBox())!
      expect(box.x).toBeGreaterThanOrEqual(0)
      expect(box.x + box.width).toBeLessThanOrEqual(width)
      expect(box.y + box.height).toBeLessThanOrEqual(height)
      await page.keyboard.press('Escape')
      await expect(open).toHaveCount(0)
    }
    for (const name of ['Lista', 'Nya jobb']) {
      await tab(page, name).click()
      await expect(page.locator('.mm-jobs > li').first()).toBeVisible()
      expect(await overflow()).toBeLessThanOrEqual(0)
    }
    await page.getByRole('button', { name: 'Filter' }).click()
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
  await expect(page.locator('.mm-group, .mm-total, .mm-count')).toHaveCount(0)
  release()
  await expect(page.locator('.mm-group').first()).toBeVisible()
  await expect(page.locator('.mm-count').first()).toBeVisible()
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
  await head(page).click()
  await setup(page).locator('.mm-choice > button').first().click()
  const choice = page.locator('.mm-option', { hasText: 'Data Engineer' })
  const promised = Number(await choice.locator('.mm-count').textContent())
  await choice.click()
  await expect.poll(() => total(page)).toBe(promised)
})

test.describe('New jobs', () => {
  const FEED = `${MAP}&view=new`
  // Jobs without a publication date stand below the days.
  const days = (page: Page) => page.locator('.mm-day[id^="mm-day-2"]')
  const dayJobs = (page: Page) =>
    page.locator('section:has(> [id^="mm-day-2"]) .mm-job')

  test('lists every job of the week by day, whatever is saved', async ({
    page,
  }) => {
    await save(page, { role: 'data_engineer', setup: 'done' })
    await board(page, FEED)
    await expect(days(page).first()).toContainText('Today')
    await expect(days(page).nth(1)).toContainText('Yesterday')
    const perDay = (await days(page).allTextContents()).map((t) =>
      Number(/(\d+) jobs?$/.exec(t.trim())![1]),
    )
    // The fixture spreads its ads over nine days; seven of them are in the week.
    expect(perDay).toHaveLength(7)
    await expect(dayJobs(page)).toHaveCount(sum(perDay))
    await expect(page.locator('.mm-job time').first()).toHaveText('08:00')
    await expect(setup(page)).toHaveCount(0)

    await page.getByRole('button', { name: /period$/ }).click()
    await page.getByRole('button', { name: 'Last 30 days' }).click()
    await expect(page).toHaveURL(/since=30/)
    await expect(days(page)).toHaveCount(9)

    // My choices says what it leaves out, in one line above.
    await page.getByRole('button', { name: /jobs shown$/ }).click()
    await page.getByRole('button', { name: 'Match my choices' }).click()
    await expect(head(page)).toContainText('Data Engineer')
    expect(await page.locator('.mm-job').count()).toBeLessThan(30)
  })

  test('changing a filter asks for the filtered jobs', async ({ page }) => {
    await board(page, `${FEED}&since=30`)
    await expect(days(page).first()).toBeVisible()
    await page.getByRole('button', { name: 'Filters' }).click()
    await pick(page, 'Level', 'Senior')
    await page.locator('.mm-panel .mm-go').click()
    await expect(page).toHaveURL(/feed=mine/)
    const seniors = await page.locator('.mm-job').count()
    await expect(page.locator('.mm-job [data-tone="senior"]')).toHaveCount(
      seniors,
    )
    await tab(page, 'Map').click()
    expect(await total(page)).toBe(seniors)
  })

  test('Back from an ad returns to the unfolded day', async ({ page }) => {
    await openBoard(page, FEED, sameDay())
    const more = page.getByRole('button', { name: 'Show all 30 jobs' })
    await expect(dayJobs(page)).toHaveCount(5)
    await more.click()
    await expect(dayJobs(page)).toHaveCount(30)
    const ad = page.locator('.mm-job a').nth(20)
    await ad.scrollIntoViewIfNeeded()
    const at = await page.evaluate(() => Math.round(scrollY))
    await ad.click()
    await expect(page.locator('.ja-detail')).toBeVisible()
    await page.goBack()
    await expect(dayJobs(page)).toHaveCount(30)
    await expect(ad).toBeFocused()
    await expect.poll(() => page.evaluate(() => Math.round(scrollY))).toBe(at)
  })

  test('jobs without a publication date stand apart, labelled as found', async ({
    page,
  }) => {
    const f = varied()
    const gone = f.ads.ads[0]
    Object.assign(gone, { published: null, first_seen: today() })
    await openBoard(page, FEED, f)
    const apart = page.getByRole('region', { name: /No publication date/ })
    await expect(apart).toContainText(gone.headline)
    await expect(apart).toContainText('Found today')
  })

  test('since the last visit is stable, and can be marked as seen', async ({
    page,
  }) => {
    const VISIT = 'jobbricks-visit'
    const cutoff = () =>
      page.evaluate(
        (k) => JSON.parse(localStorage.getItem(k)!).cutoff?.at ?? null,
        VISIT,
      )
    // A visit counts only when every source was read.
    const f = Object.assign(varied(), { links: { ads: [] } })
    // What the fixture finds this morning is still ahead when the test runs at night.
    const minuteAgo = new Date(Date.now() - 60_000).toISOString()
    for (const a of f.ads.ads)
      if (Date.parse(a.first_seen) > Date.now()) a.first_seen = minuteAgo
    await openBoard(page, `${FEED}&since=visit`, f)
    await expect(page.getByText('This is your first visit')).toBeVisible()
    await page.waitForFunction((k) => localStorage.getItem(k), VISIT)
    // Two days pass.
    await page.addInitScript((k) => {
      if (origin === 'null' || sessionStorage.getItem('aged')) return
      sessionStorage.setItem('aged', '1')
      const v = JSON.parse(localStorage.getItem(k)!)
      const back = 2 * 86_400_000
      v.latest = new Date(Date.parse(v.latest) - back).toISOString()
      v.active -= back
      localStorage.setItem(k, JSON.stringify(v))
    }, VISIT)
    await page.goto('about:blank')
    await page.goto(`/${FEED}&since=visit`)
    await expect(page.locator('.mm-job').first()).toBeVisible()
    const was = await cutoff()
    expect(was).not.toBeNull()
    await page.locator('.mm-job a').first().click()
    await page.goBack()
    await tab(page, 'Map').click()
    await tab(page, 'New jobs').click()
    await page.reload()
    await expect(page.locator('.mm-job').first()).toBeVisible()
    expect(await cutoff()).toBe(was)
    await page.getByRole('button', { name: 'Mark all as seen' }).click()
    await expect(page.getByText('No new jobs in this period.')).toBeVisible()
  })

  test('it says so when filters are not applied, and asks for missing choices', async ({
    page,
  }) => {
    await board(page, `${FEED}&pub=7`)
    await expect(days(page).first()).toBeVisible()
    const filters = page.locator('.mm-filters')
    await expect(filters).toHaveText('Filters')
    await filters.click()
    await expect(page).toHaveURL(/feed=mine/)
    await expect(filters).toHaveText('Filters (1)')

    await page.goto('about:blank')
    await save(page, { setup: 'skipped' })
    await board(page, FEED)
    await page.getByRole('button', { name: /jobs shown$/ }).click()
    await page.getByRole('button', { name: 'Match my choices' }).click()
    await expect(setup(page).locator('.mm-choice')).toHaveCount(3)
  })

  test('a failed load does not move the last visit', async ({ page }) => {
    await board(page, FEED, { fail: { ads: 503 } })
    await expect(page.locator('.ja-empty')).toBeVisible()
    expect(
      await page.evaluate(() => localStorage.getItem('jobbricks-visit')),
    ).toBeNull()
  })

  test('a shared feed opens on a wide screen too', async ({ page }) => {
    await page.setViewportSize({ width: 1440, height: 900 })
    await board(page, FEED)
    await expect(days(page).first()).toBeVisible()
    await tab(page, 'Map').click()
    await expect(page.locator('canvas').first()).toBeVisible()
    await expect(page.locator('.mm')).toHaveCount(0)
  })
})
