/** #jobs: the lists, my stack, search, a filter, an opened ad with the whole text, and the back button. */
import { test, expect } from './test'
import { board, shots, tab } from './job-board-helpers'
import { jobAssistantFixture } from './fixtures/job-assistant'

test('my stack, search, a filter, an opened ad with its tags and the whole ad, and the back button', async ({
  page,
}) => {
  await page.setViewportSize({ width: 1440, height: 900 })
  await board(page)
  // Without a stack the board opens on every ad.
  await expect(tab(page, 'All')).toHaveAttribute('aria-pressed', 'true')
  await expect(tab(page, 'All')).toContainText('30')
  await expect(page.locator('.page-head-sentence')).toHaveCount(0)
  // dbt and Kubernetes cover every ad: two of two, or two of three with SQL, both good fits.
  await page.getByRole('button', { name: /^\+ dbt/ }).click()
  // Learn next: Kubernetes would make the other 15 ads a good fit.
  await page.getByRole('button', { name: '+ Kubernetes 15 more ads' }).click()
  await expect(page).toHaveURL(/stack=dbt%2CKubernetes/)
  await page.getByRole('button', { name: /^Good fit/ }).click()
  await expect(tab(page, 'Good fit')).toContainText('30')
  await page.getByRole('button', { name: /^All/ }).click()

  await page.getByRole('searchbox', { name: 'Search jobs' }).fill('dbt')
  await expect(page).toHaveURL(/q=dbt/)
  // Every ad names dbt among its technologies.
  await expect(tab(page, 'All')).toContainText('30')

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
  // The ad's technologies, those in the stack marked; one filters the board.
  const asks = page.locator('section:has(#ja-asks)')
  await expect(asks.locator('li[data-have]')).toHaveCount(2)
  await expect(page.locator('.ja-facts')).toContainText('in your stack')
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

test('upcoming roles: chance in percent, the quiet filter, and a name filters the board', async ({
  page,
}) => {
  await board(page, '#jobs?tab=upcoming')
  const rows = page.locator(
    'section[aria-labelledby="ja-upcoming-title"] tbody tr',
  )
  await expect(rows).toHaveCount(3)
  await expect(rows.first()).toContainText('Testbolag A AB')
  await expect(rows.first()).toContainText('72 %')
  await page.getByRole('checkbox').check()
  // No open ad on Platsbanken, other boards or the career board; Sökbolag's career board is not
  // covered, so it stays in with its gap shown.
  await expect(rows).toHaveCount(2)
  await expect(rows.nth(1)).toContainText('Sökbolag AB')
  await expect(rows.nth(1)).toContainText('0 · 0 · –')
  await expect(rows.first()).toContainText('Tyst Bolag AB')
  // Covered by every source and holding no ad: said, not shown as a bare zero.
  await expect(rows.first()).toContainText(
    'No open Data/IT ad observed in the watched sources',
  )
  await expect(rows.first()).toContainText('Contract award from Testkommunen')
  await page.getByRole('checkbox').uncheck()
  // A name filters the board on the organisation number, not on the name.
  await page.getByRole('button', { name: 'Testbolag A AB' }).click()
  await expect(page).toHaveURL(/org=5560000001/)
  await expect(
    page.locator('.ja-lists nav .ja-tab[aria-pressed="true"] .ja-count'),
  ).toHaveText('5')
  await expect(page.locator('.ja-org-filter')).toContainText('Testbolag A AB')
  for (const item of await page.locator('a.ja-item').all())
    await expect(item).toContainText('Testbolag A AB')
})

test('upcoming roles without a forecast still list the verified events', async ({
  page,
}) => {
  const f = jobAssistantFixture()
  // A failed gate publishes the gate and no employers.
  const failed = { ...f.signals, gate: { passed: false }, employers: {} }
  await board(page, '#jobs?tab=upcoming', {
    ...f,
    signals: failed as unknown as typeof f.signals,
  })
  const rows = page.locator(
    'section[aria-labelledby="ja-upcoming-title"] tbody tr',
  )
  await expect(rows).toHaveCount(3)
  await expect(
    page.getByText(/No forecast today; the events stand/),
  ).toBeVisible()
  await expect(page.getByRole('columnheader', { name: /Model/ })).toHaveCount(0)
})

test('new contract awards: lots, kind, two kinds of evidence, the stack and an award-only supplier', async ({
  page,
}) => {
  await board(page, '#jobs?tab=upcoming')
  await page.getByRole('button', { name: 'New contract awards' }).click()
  const items = page.locator('.ja-awards-feed > li')
  await expect(items).toHaveCount(2)
  // Newest publication in TED first, whatever the supplier's other events.
  const first = items.first()
  await expect(first).toContainText('Ramavtal dataplattform')
  await expect(first).toContainText('Framework agreement')
  await expect(first).toContainText('Buyer: Testkommunen')
  await expect(first).toContainText('LOT-0002 Analys och BI')
  await expect(first).toContainText('(one of 3 winners)')
  await expect(first).toContainText('awarded')
  await expect(first).toContainText(
    'In the procurement documents: Kubernetes (”kubernetes”)',
  )
  await expect(
    first.getByRole('link', { name: 'TED 100-2026' }),
  ).toHaveAttribute('href', 'https://ted.europa.eu/en/notice/-/detail/100-2026')
  // Search-only notices say their lots are not verified.
  await expect(items.nth(1)).toContainText('lots and winners not verified')
  // The supplier has no ads: its panel opens on its organisation number.
  await first.getByRole('button', { name: 'Tyst Bolag AB' }).click()
  await expect(page).toHaveURL(/org=5560000002/)
  await expect(page.locator('.ja-company')).toContainText('Tyst Bolag AB')
  await expect(page.locator('.ja-company')).toContainText(
    'No open Data/IT ad observed in the watched sources',
  )
})

test('with a stack, awards match on either evidence and open ads are compared with it', async ({
  page,
}) => {
  await board(page, '#jobs?tab=upcoming&stack=Kubernetes')
  await page.getByRole('button', { name: 'New contract awards' }).click()
  const items = page.locator('.ja-awards-feed > li')
  await expect(items).toHaveCount(1)
  await expect(items.first()).toContainText(
    'In the procurement documents: Kubernetes',
  )
  await expect(items.first()).toContainText(
    'No matching ad observed in the watched sources',
  )
})
