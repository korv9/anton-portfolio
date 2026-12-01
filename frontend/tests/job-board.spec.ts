/** #jobs: the list tabs, search, a filter, an opened ad with the whole text, and the back button. */
import { test, expect } from './test'
import { board, shots, tab } from './job-board-helpers'

test('search, a filter, an opened ad with its tags and the whole ad, and the back button', async ({
  page,
}) => {
  await page.setViewportSize({ width: 1440, height: 900 })
  await board(page)
  // Good fit is strong and possible: 18 of the fixture's 30 ads.
  await expect(tab(page, 'Good fit')).toHaveAttribute('aria-pressed', 'true')
  await expect(tab(page, 'Good fit')).toContainText('18')
  await expect(tab(page, 'All')).toContainText('30')
  await expect(page.locator('kbd')).toHaveCount(0)
  // The list says what it is; no lead sentence sits above the controls.
  await expect(
    page.getByRole('heading', { level: 2, name: 'Ads 18' }),
  ).toBeVisible()
  await expect(page.getByRole('list', { name: /^Ads/ })).toBeVisible()
  await expect(page.locator('.page-head-sentence')).toHaveCount(0)

  await page.getByRole('searchbox', { name: 'Search jobs' }).fill('dbt')
  await expect(page).toHaveURL(/q=dbt/)
  await expect(tab(page, 'All')).toContainText('15')

  await page.getByText('Filters', { exact: true }).click()
  await page.getByLabel('Place').selectOption('Solna')
  await expect(page).toHaveURL(/place=Solna/)
  for (const item of await page.locator('a.ja-item').all())
    await expect(item).toContainText('Solna')

  const first = page.locator('a.ja-item').first()
  const title = await first.locator('.ja-item-title').innerText()
  await first.click()
  await expect(page).toHaveURL(/ad=\d+/)
  await expect(page.locator('#ja-detail-title')).toHaveText(title)
  const asks = page.locator('section:has(#ja-asks)')
  await expect(asks).toContainText('Required')
  await expect(asks).toContainText('Nice to have')
  // One click on the ad shows the whole text, with nothing more to open.
  await expect(page.locator('.ja-lead')).toHaveText('Vi söker en dataingenjör.')
  await expect(page.locator('.ja-rest')).toBeVisible()
  await expect(page.locator('.ja-rest')).toContainText(
    'Meriterande med Kubernetes.',
  )
  await expect(page.getByText('Read the whole ad')).toHaveCount(0)
  await expect(
    page.getByRole('link', { name: /Apply at the employer/ }),
  ).toHaveAttribute('href', /^https:\/\/arbetsformedlingen\.se\//)
  if (shots) await page.screenshot({ path: `${shots}/desk-desktop.png` })

  await page.goBack()
  await expect(page).not.toHaveURL(/ad=/)
  await expect(page).toHaveURL(/q=dbt/)
})
