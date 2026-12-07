/** #jobbricks: role and place as the entry, core technology shares, the lists, Filters, an opened ad,
 * and Watch employers (upcoming jobs and new contracts). */
import { test, expect } from './test'
import { board, shots, tab } from './job-board-helpers'

const now = (page: import('@playwright/test').Page) =>
  page.locator('.ja-scope-now')

const openFilters = async (page: import('@playwright/test').Page) => {
  const btn = page.locator('.ja-filter-toggle')
  if ((await btn.getAttribute('aria-expanded')) !== 'true') await btn.click()
}

test('role and place: All of Sweden by default, a county, a municipality, old links', async ({
  page,
}) => {
  await page.setViewportSize({ width: 1440, height: 900 })
  await board(page)
  // Default landing view is Overview; clicking Ads enters the daily desk.
  await expect(page.locator('.ja-overview')).toBeVisible()
  await tab(page, 'Ads').click()
  await openFilters(page)
  // Default place is All of Sweden (30 Platsbanken + 2 verified ATS = 32).
  await expect(now(page)).toContainText(
    'Every role · All of Sweden (default) · 32 current ads',
  )
  await expect(tab(page, 'Ads')).toHaveAttribute('aria-pressed', 'true')
  await expect(page.getByRole('button', { name: /^Good fit/ })).toHaveCount(0)

  // Selecting Stockholms län narrows to 17 ads and survives a reload.
  await page.getByLabel('Place').selectOption('Stockholms län')
  await expect(page).toHaveURL(/place=Stockholms/)
  await expect(now(page)).toContainText('Stockholms län · 17 current ads')
  // Core technologies: real shares of the 16 Platsbanken ads in Stockholm.
  const core = page.locator('.ja-core')
  await expect(core).toContainText('dbt100 % · 16/16')
  await expect(core).toContainText('SQL50 % · 8/16')
  await expect(core).toContainText('Few ads')
  await page.reload()
  await openFilters(page)
  await expect(now(page)).toContainText('Stockholms län · 17 current ads')
  // Another county, then a municipality of it.
  await page.getByLabel('Place').selectOption('Västra Götalands län')
  await expect(now(page)).toContainText('Västra Götalands län · 7 current ads')
  await page.getByLabel('Place').selectOption('Göteborg')
  await expect(page).toHaveURL(/place=G%C3%B6teborg/)
  for (const item of await page.locator('a.ja-item').all())
    await expect(item).toContainText('Göteborg')
  // A role narrows the ads; role and place stay when the view changes.
  await page.getByLabel('Role').selectOption('data_engineer')
  await expect(page).toHaveURL(/role=data_engineer/)
  await page.getByRole('button', { name: 'Upcoming' }).click()
  await expect(now(page)).toContainText('Data Engineer · Göteborg')
  await tab(page, 'Ads').click()
  await expect(now(page)).toContainText('Data Engineer · Göteborg')
  // An old link: a role category, a municipality and the removed good-fit list.
  await page.goto('/#jobbricks?role=data_engineering&place=Solna&list=good')
  await openFilters(page)
  await expect(now(page)).toContainText('Data Engineer · Solna')
  await expect(tab(page, 'Ads')).toHaveAttribute('aria-pressed', 'true')
  if (shots) await page.screenshot({ path: `${shots}/desk-desktop.png` })
})

test('the stack sorts, required technologies filter, and an ad says which chosen ones it names', async ({
  page,
}) => {
  await board(page, '#jobbricks?place=sverige')
  await openFilters(page)
  // A core technology adds to My stack: the sort, not a filter (30 Platsbanken + 2 ATS).
  await page.locator('.ja-core').getByRole('button', { name: /^dbt/ }).click()
  await expect(page).toHaveURL(/stack=dbt/)
  await expect(page.locator('#ja-list-head')).toContainText('32')
  // A required technology, inside Filters, leaves the ads that name it.
  await page.locator('.ja-techs').getByRole('button', { name: /^SQL/ }).click()
  await expect(page).toHaveURL(/skill=SQL/)
  await expect(page.locator('#ja-list-head')).toContainText('15')
  await expect(page.locator('.ja-facts-stack')).toContainText('SQL')
  await page.getByLabel('Work form').selectOption('remote')
  await expect(page).toHaveURL(/work=remote/)

  await page.goto('/#jobbricks?place=sverige&stack=dbt')
  const first = page.locator('a.ja-item').first()
  const title = await first.locator('.ja-item-title').innerText()
  await first.click()
  await expect(page).toHaveURL(/ad=\d+/)
  await expect(page.locator('#ja-detail-title')).toHaveText(title)
  await expect(page.locator('section:has(#ja-asks) li[data-have]')).toHaveCount(
    1,
  )
  await expect(page.locator('.ja-lead')).toHaveText('Vi söker en dataingenjör.')
  await page.goBack()
  await expect(page).not.toHaveURL(/ad=/)
})

test('saved jobs are found again whatever the role and place', async ({
  page,
}) => {
  // A mark kept on this device, on an ad in Stockholm (Data Engineer 1); the scope is elsewhere.
  await page.addInitScript(() =>
    localStorage.setItem('job-assistant-status:1000', 'applied'),
  )
  await board(page, '#jobbricks?place=Solna&role=bi_developer')
  await page.getByRole('button', { name: /^Profile/ }).click()
  await page.getByRole('button', { name: /^Applied / }).click()
  await expect(page.locator('.ja-card-row')).toHaveCount(1)
  await expect(page.locator('.ja-card-row')).toContainText('Data Engineer 1')
})

test('upcoming jobs: verified career-board positions and model signals, placed by their own place', async ({
  page,
}) => {
  await board(page, '#jobbricks?tab=upcoming&place=Stockholms%20l%C3%A4n')
  const section = page.locator('section[aria-labelledby="ja-upcoming-title"]')
  await expect(section).toContainText('Open on career boards (verified)')
  // Stockholms län: the Stockholm position, not the remote one (its location names no place).
  await expect(
    section.getByRole('link', { name: 'Data Engineer' }),
  ).toHaveCount(1)
  await expect(section).toContainText('Stockholm, Stockholms län')
  await expect(section).toContainText('source: its career board')
  // The signal is placed by the employer's own ads (Stockholm), not its head office.
  await expect(section).toContainText('Testbolag A AB')
  await expect(section).toContainText('model: 72 %')
  await expect(section).not.toContainText('Tyst Bolag AB')
  // The whole country: the remote position too, its place said to be unknown.
  await openFilters(page)
  await page.getByLabel('Place').selectOption('sverige')
  await expect(section).toContainText('Place not stated (Remote)')
  // A role: the BI employer's signal, no Data Engineer position.
  await page.getByLabel('Role').selectOption('bi_developer')
  await expect(section).toContainText('Tyst Bolag AB')
  await expect(section).toContainText('model: 41 %')
  await expect(section).toContainText('No position matches.')
})

test('new contracts: where performed, a nationwide one marked, unknown place left out unless asked', async ({
  page,
}) => {
  await board(page, '#jobbricks?tab=upcoming&place=Stockholms%20l%C3%A4n')
  await page.getByRole('button', { name: 'New contracts' }).click()
  const items = page.locator('.ja-awards-feed > li')
  // Stockholms län: the nationwide contract and the one performed in the county, newest first.
  await expect(items).toHaveCount(2)
  await expect(items.first()).toContainText('Ny webbplats')
  await expect(items.first()).toContainText(
    'Performed: Nationwide (anywhere in Sweden)',
  )
  await expect(items.first()).toContainText(
    'Could need (reading of the procurement, not a vacancy): Frontend developer (”webbplats”)',
  )
  await expect(items.nth(1)).toContainText('Performed: Stockholms län')
  await expect(items.nth(1)).toContainText('Framework agreement')
  await expect(items.nth(1)).toContainText('(one of 3 winners)')
  await expect(
    items.nth(1).getByRole('link', { name: 'TED 100-2026' }),
  ).toHaveAttribute('href', 'https://ted.europa.eu/en/notice/-/detail/100-2026')
  // The period is kept in the address and the view stays.
  await page.getByLabel('Period').selectOption('365')
  await expect(page).toHaveURL(/days=365/)
  await expect(items).toHaveCount(2)
  // A contract whose notice gives no place is left out until asked for, and says so.
  await page
    .getByLabel('Include contracts whose place of performance is not stated')
    .check()
  await expect(items).toHaveCount(3)
  await expect(items.nth(2)).toContainText('Place of performance not stated')
  await expect(items.nth(2)).toContainText('lots and winners not verified')
  // A role keeps the contracts its text reads as needing it.
  await openFilters(page)
  await page.getByLabel('Role').selectOption('data_engineer')
  await expect(items).toHaveCount(2)
  // An award-only supplier opens its dedicated Employers dossier.
  await items.first().getByRole('button', { name: 'Tyst Bolag AB' }).click()
  await expect(page).toHaveURL(/tab=employers/)
  await expect(page).toHaveURL(/org=5560000002/)
  await expect(page.locator('.ja-dossier')).toContainText('Tyst Bolag AB')
})
