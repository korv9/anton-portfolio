/** #jobbricks: role and place on the map, an opened ad, saved jobs, and Watch employers
 * (career boards, hiring signals and new contracts on the brick canvas). */
import { test, expect } from './test'
import { board, shots, tab } from './job-board-helpers'

const rail = (page: import('@playwright/test').Page) =>
  page.locator('.jm-editorial-rail')

test('role and place: All of Sweden by default, a county, a municipality, old links', async ({
  page,
}) => {
  await page.setViewportSize({ width: 1440, height: 900 })
  await board(page)
  // Default landing view is Overview; the Map tab holds the ads.
  await expect(page.locator('.ja-overview')).toBeVisible()
  await tab(page, 'Map').click()
  // Default place is All of Sweden (30 Platsbanken + 2 verified ATS = 32).
  await expect(rail(page).locator('.jm-ed-count')).toContainText('32 ads')

  // Selecting Stockholms län narrows to 17 ads and survives a reload.
  await rail(page).getByLabel('Filter by place').selectOption('Stockholms län')
  await expect(page).toHaveURL(/place=Stockholms/)
  await expect(rail(page).locator('.jm-ed-count')).toContainText('17 ads')
  await page.reload()
  await expect(rail(page).locator('.jm-ed-count')).toContainText('17 ads')
  // Another county, then a municipality of it: the focused group lists only Göteborg ads.
  await rail(page)
    .getByLabel('Filter by place')
    .selectOption('Västra Götalands län')
  await expect(rail(page).locator('.jm-ed-count')).toContainText('7 ads')
  await page.goto(
    '/#jobbricks?tab=ads&view=map&group=role&focus=data_engineer&place=G%C3%B6teborg',
  )
  const cards = page.locator('a.jm-card')
  await expect(cards.first()).toBeVisible()
  for (const card of await cards.all())
    await expect(card).toContainText('Göteborg')
  // A role narrows the ads and is kept in the address.
  await page.goto('/#jobbricks?tab=ads&view=map&place=G%C3%B6teborg')
  await rail(page).getByLabel('Filter by role').selectOption('data_engineer')
  await expect(page).toHaveURL(/role=data_engineer/)
  // An old link: a role category, a municipality and the removed good-fit list open the map.
  await page.goto('/#jobbricks?role=data_engineering&place=Solna&list=good')
  await expect(rail(page).getByLabel('Filter by role')).toHaveValue(
    'data_engineer',
  )
  await expect(tab(page, 'Map')).toHaveAttribute('aria-pressed', 'true')
  if (shots) await page.screenshot({ path: `${shots}/desk-desktop.png` })
})

test('a required technology filters the map, and an opened ad says which chosen ones it names', async ({
  page,
}) => {
  await board(page, '#jobbricks?place=sverige')
  // A required technology leaves the ads that name it (32 → 15).
  await rail(page).getByRole('button', { name: 'SQL', exact: true }).click()
  await expect(page).toHaveURL(/skill=SQL/)
  await expect(rail(page).locator('.jm-ed-count')).toContainText('15 ads')

  // An ad opened from its link: the ad text is immediate, and extracted technologies fold below.
  await page.goto('/#jobbricks?place=sverige&stack=dbt&ad=1000')
  await expect(page.locator('#ja-detail-title')).toHaveText('Data Engineer 1')
  await expect(page.locator('.ja-lead')).toHaveText('Vi söker en dataingenjör.')
  await page
    .locator('.ja-ad-secondary details.ja-fold summary', {
      hasText: /Extracted technologies/i,
    })
    .click()
  await expect(page.locator('.ja-ad-secondary li[data-have]')).toHaveCount(1)
  await page.goBack()
  await expect(page).not.toHaveURL(/ad=/)
  await expect(page.locator('.jm-ed-count')).toBeVisible()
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
  await expect(page.locator('.jb-brick-wall .jb-card')).toHaveCount(1)
  await expect(page.locator('.jb-brick-wall .jb-card')).toContainText(
    'Data Engineer 1',
  )
})

test('upcoming jobs: career boards and hiring signals on the canvas, narrowed by role and place', async ({
  page,
}) => {
  await board(page, '#jobbricks?tab=upcoming&place=Stockholms%20l%C3%A4n')
  const section = page.locator('section[aria-labelledby="ja-upcoming-title"]')
  const upcomingRail = section.getByRole('complementary', {
    name: 'Upcoming filters',
  })
  // Career boards: the verified positions are drawn on the brick canvas.
  await expect(
    upcomingRail.getByRole('button', { name: 'Career boards' }),
  ).toHaveAttribute('aria-pressed', 'true')
  await expect(section.locator('.jm-canvas')).toBeVisible()
  // Hiring signals in Stockholms län: the employer placed by its own ads there.
  await upcomingRail.getByRole('button', { name: 'Hiring signals' }).click()
  await expect(section.locator('.jm-canvas')).toBeVisible()
  // The whole country and a role: the BI employer's signal, no verified BI position.
  await upcomingRail.getByLabel('Filter by place').selectOption('')
  await upcomingRail.getByLabel('Filter by role').selectOption('bi_developer')
  await expect(page).toHaveURL(/role=bi_developer/)
  await expect(section.locator('.jm-canvas')).toBeVisible()
  await upcomingRail.getByRole('button', { name: 'Career boards' }).click()
  await expect(section).toContainText('No career-board position matches.')
  // Reset returns to every role in All of Sweden.
  await upcomingRail.getByRole('button', { name: 'Reset' }).click()
  await expect(upcomingRail.getByLabel('Filter by role')).toHaveValue('')
  await expect(upcomingRail.getByLabel('Filter by place')).toHaveValue('')
})

test('new contracts: drawn on the canvas, the period kept in the address', async ({
  page,
}) => {
  await board(page, '#jobbricks?tab=upcoming&place=Stockholms%20l%C3%A4n')
  const section = page.locator('section[aria-labelledby="ja-upcoming-title"]')
  const upcomingRail = section.getByRole('complementary', {
    name: 'Upcoming filters',
  })
  await upcomingRail.getByRole('button', { name: 'New contracts' }).click()
  await expect(section.locator('.jm-canvas')).toBeVisible()
  // The period is kept in the address and the view stays.
  await upcomingRail.getByRole('button', { name: '365d' }).click()
  await expect(page).toHaveURL(/days=365/)
  await expect(upcomingRail).toContainText('Last 365 days')
  await expect(section.locator('.jm-canvas')).toBeVisible()
})
