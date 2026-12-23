/** Sprint 3.10: one-row mobile header, the small menu, and page scrolling below 960 px. */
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
    await expect(header.getByRole('button')).toHaveCount(1)
    await expect(header.getByRole('link')).toHaveText(['jobBricks', 'About me'])
    for (const control of await header.locator('a, button').all()) {
      if (!(await control.isVisible())) continue
      expect((await control.boundingBox())!.height).toBeGreaterThanOrEqual(44)
    }
    const overflow = await header.evaluate((e) => e.scrollWidth - e.clientWidth)
    expect(overflow).toBeLessThanOrEqual(0)
  })

test('the menu is a small panel under its button that closes every way', async ({
  page,
  browserName,
}) => {
  await page.setViewportSize({ width: 390, height: 844 })
  await board(page, '#jobbricks?tab=ads')
  const toggle = page.getByRole('button', { name: 'Menu', exact: true })
  const menu = page.locator('.site-menu')

  await toggle.click()
  await expect(menu).toBeVisible()
  const [button, box] = [
    (await toggle.boundingBox())!,
    (await menu.boundingBox())!,
  ]
  expect(box.width).toBeGreaterThanOrEqual(200)
  expect(box.width).toBeLessThanOrEqual(230)
  expect(box.y).toBeGreaterThanOrEqual(button.y + button.height)
  expect(box.y - button.y - button.height).toBeLessThan(12)
  expect(Math.abs(box.x + box.width - button.x - button.width)).toBeLessThan(2)
  expect(box.height).toBeLessThan(420)
  await expect(menu.locator('nav a')).toHaveText([
    'Overview',
    'Map',
    'Employers',
    'Upcoming',
    'Data Platform',
    'Profile',
  ])
  await expect(menu.locator('[aria-current="page"]')).toHaveText('Map')
  await page.keyboard.press('Escape')
  await expect(menu).toBeHidden()
  await expect(toggle).toBeFocused()

  await expect(page.locator('.mm-group').first()).toBeVisible()
  // The page behind stays alive: it scrolls, and a tap outside closes the menu.
  await toggle.click()
  await page.setViewportSize({ width: 390, height: 640 })
  await page.mouse.move(60, 500)
  await page.mouse.wheel(0, 200)
  await expect.poll(() => page.evaluate(() => scrollY)).toBeGreaterThan(0)
  await expect(menu).toBeVisible()
  await page.mouse.click(4, 600)
  await expect(menu).toBeHidden()

  // Safari leaves links out of the Tab order unless the reader has asked for them.
  if (browserName === 'webkit') return
  // Keyboard: the panel follows its button in the tab order.
  await toggle.focus()
  await page.keyboard.press('Enter')
  await page.keyboard.press('Tab')
  await expect(menu.getByRole('link', { name: 'Overview' })).toBeFocused()
  await menu.getByRole('link', { name: 'Employers' }).click()
  await expect(page).toHaveURL(/tab=employers/)
  await expect(menu).toBeHidden()
})

test('a tablet page scrolls past the first screen of jobs', async ({
  page,
}) => {
  await page.setViewportSize({ width: 820, height: 400 })
  await board(page, '#jobbricks?tab=ads')
  await expect(page.locator('.mm-group').first()).toBeVisible()
  await page.mouse.move(400, 300)
  await page.mouse.wheel(0, 300)
  await expect.poll(() => page.evaluate(() => scrollY)).toBeGreaterThan(0)
})
