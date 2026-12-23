/** Sprint 3.10: one-row mobile header, the Menu sheet, and page scrolling below 960 px. */
import { test, expect } from './test'
import { board } from './job-board-helpers'

for (const width of [320, 390, 768])
  test(`header is one compact row without sideways scrolling at ${width} px`, async ({
    page,
  }) => {
    await page.setViewportSize({ width, height: 844 })
    await board(page, '#jobbricks?tab=ads')
    const header = page.locator('.site-header')
    const box = (await header.boundingBox())!
    expect(box.height).toBeGreaterThanOrEqual(56)
    expect(box.height).toBeLessThanOrEqual(64)
    await expect(header.getByRole('button')).toHaveText(['Menu'])
    await expect(header.getByRole('link')).toHaveText(['jobBricks', 'About me'])
    for (const control of await header.locator('a, button').all()) {
      if (!(await control.isVisible())) continue
      expect((await control.boundingBox())!.height).toBeGreaterThanOrEqual(44)
    }
    const overflow = await header.evaluate((e) => e.scrollWidth - e.clientWidth)
    expect(overflow).toBeLessThanOrEqual(0)
  })

test('menu opens, marks the current page, closes every way and returns focus', async ({
  page,
}) => {
  await page.setViewportSize({ width: 390, height: 844 })
  await board(page, '#jobbricks?tab=ads')
  const toggle = page.getByRole('button', { name: 'Menu', exact: true })
  const menu = page.getByRole('dialog', { name: 'Menu' })
  const scroll = () =>
    page.evaluate(() => getComputedStyle(document.documentElement).overflowY)

  await toggle.click()
  await expect(menu).toBeVisible()
  await expect(menu.locator('nav a')).toHaveText([
    'Overview',
    'Map',
    'Employers',
    'Upcoming',
    'Data Platform',
    'Profile',
  ])
  await expect(menu.locator('[aria-current="page"]')).toHaveText('Map')
  expect(await scroll()).toBe('hidden')
  await page.keyboard.press('Escape')
  await expect(menu).toBeHidden()
  await expect(toggle).toBeFocused()
  expect(await scroll()).not.toBe('hidden')

  await toggle.click()
  await page.mouse.click(195, 60)
  await expect(menu).toBeHidden()

  await toggle.click()
  await menu.getByRole('link', { name: 'Employers' }).click()
  await expect(page).toHaveURL(/tab=employers/)
  await expect(menu).toBeHidden()

  // Rotating to a wide screen must not leave the page inert behind a hidden menu.
  await toggle.click()
  await page.setViewportSize({ width: 1200, height: 800 })
  await expect(menu).toBeHidden()
  await expect(page.locator('.site-tabs')).toBeVisible()
})

test('a tablet page scrolls past the first screen of jobs', async ({
  page,
}) => {
  await page.setViewportSize({ width: 820, height: 400 })
  await board(page, '#jobbricks?tab=ads')
  await expect(page.locator('.jb-mobile-surface')).toBeVisible()
  await page.mouse.move(400, 300)
  await page.mouse.wheel(0, 300)
  await expect.poll(() => page.evaluate(() => scrollY)).toBeGreaterThan(0)
})
