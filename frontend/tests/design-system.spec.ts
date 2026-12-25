import { test, expect } from './test'

test('the desktop homepage is a unified minimalist typographic composition', async ({
  page,
  isMobile,
}) => {
  test.skip(isMobile, 'checks the desktop two-column composition')
  await page.setViewportSize({ width: 1440, height: 900 })
  await page.emulateMedia({ reducedMotion: 'reduce' })
  await page.goto('/#start')

  // No signature, no bricks, no decorative arrows.
  await expect(page.locator('.home-signature')).toHaveCount(0)
  await expect(page.locator('.jb-brick, .jb-cluster')).toHaveCount(0)

  // Name and approved About copy are visible immediately without scrolling.
  const name = page.locator('#home-name')
  await expect(name).toBeVisible()
  await expect(name).toHaveText('Anton Ernstsson')
  await expect(name).toHaveCSS('color', 'rgb(245, 242, 237)')
  await expect(page.locator('.home-about-copy')).toContainText(
    'Junior Data Engineer with a focus on AI.',
  )
  await expect(page.locator('.home-about-copy')).toContainText(
    'Based in Stockholm. Open to work.',
  )
  await expect(page.locator('.home-about-copy')).toContainText(
    'This site is a collection of my projects and interactive demos.',
  )

  // Exact navigation order across the three groups.
  const navItems = page.locator(
    '.home-nav .home-nav-item, .home-nav .cv-trigger',
  )
  await expect(navItems).toHaveText([
    'About',
    'Experience',
    'Education',
    'jobBricks',
    'Data Platform',
    'HTR Tables',
    'CV',
    'GitHub',
    'LinkedIn',
    'Email',
  ])

  // Direct one-click project destinations.
  await expect(
    page.locator('.home-nav a', { hasText: 'jobBricks' }),
  ).toHaveAttribute('href', '#jobbricks')
  await expect(
    page.locator('.home-nav a', { hasText: 'Data Platform' }),
  ).toHaveAttribute('href', '#platform')
  await expect(
    page.locator('.home-nav a', { hasText: 'HTR Tables' }),
  ).toHaveAttribute('href', '#htr-tables')

  // No horizontal overflow.
  const overflow = await page.evaluate(
    () => document.documentElement.scrollWidth - window.innerWidth,
  )
  expect(overflow).toBeLessThanOrEqual(0)
})

test('informational sections, history, language and theme switching work cleanly', async ({
  page,
  isMobile,
}) => {
  test.skip(isMobile, 'desktop section switching check')
  await page.setViewportSize({ width: 1440, height: 900 })
  await page.goto('/#start')

  // Switch to Experience and verify inline editorial content without modal.
  await page.getByRole('button', { name: 'Experience' }).click()
  await expect(page).toHaveURL(/#erfarenhet$/)
  await expect(page.locator('.home-content')).toContainText('Avtalat')
  await expect(page.locator('.home-content')).toContainText('Fora AB')
  await expect(page.locator('.home-content')).toContainText('Delicato AB')

  // Switching language and theme preserves the active section.
  await page.getByRole('button', { name: 'Svenska' }).click()
  await expect(page).toHaveURL(/#erfarenhet$/)
  await expect(page.locator('.home-content')).toContainText('LIA-praktik')
  await page.getByRole('button', { name: /ljust/i }).click()
  await expect(page.locator('.home-shell')).toHaveAttribute(
    'data-js-theme',
    'light',
  )
  await expect(page).toHaveURL(/#erfarenhet$/)

  // Switch to Education and verify verified institutions and degree project.
  await page.getByRole('button', { name: 'Utbildning' }).click()
  await expect(page).toHaveURL(/#utbildning$/)
  await expect(page.locator('.home-content')).toContainText(
    'JENSEN Yrkeshögskola',
  )
  await expect(page.locator('.home-content')).toContainText('Examensarbete')

  // Browser Back returns to Experience, then About.
  await page.goBack()
  await expect(page).toHaveURL(/#erfarenhet$/)
  await page.goBack()
  await expect(page).toHaveURL(/#start$/)

  // CV viewer opens directly.
  await page.getByRole('button', { name: 'Visa CV' }).click()
  await expect(page.locator('dialog.cv-viewer[open]')).toBeVisible()
  await page.keyboard.press('Escape')
})

test('mobile homepage is a single-column interactive index with inline expansion', async ({
  page,
}) => {
  await page.setViewportSize({ width: 390, height: 844 })
  await page.goto('/#start')

  // Name appears once at the top.
  await expect(page.locator('#home-name')).toHaveCount(1)
  await expect(page.locator('#home-name')).toHaveText('Anton Ernstsson')

  const aboutBtn = page.getByRole('button', { name: 'About' })
  const expBtn = page.getByRole('button', { name: 'Experience' })

  // About is expanded by default.
  await expect(aboutBtn).toHaveAttribute('aria-expanded', 'true')
  await expect(expBtn).toHaveAttribute('aria-expanded', 'false')

  // Expanding Experience collapses About.
  await expBtn.click()
  await expect(expBtn).toHaveAttribute('aria-expanded', 'true')
  await expect(aboutBtn).toHaveAttribute('aria-expanded', 'false')
  await expect(page.locator('.home-mobile-panel')).toContainText('Avtalat')

  // Clicking the expanded section collapses it.
  await expBtn.click()
  await expect(expBtn).toHaveAttribute('aria-expanded', 'false')
  await expect(page.locator('.home-mobile-panel')).toHaveCount(0)

  // No horizontal overflow at 320px.
  await page.setViewportSize({ width: 320, height: 667 })
  const overflow = await page.evaluate(
    () => document.documentElement.scrollWidth - window.innerWidth,
  )
  expect(overflow).toBeLessThanOrEqual(0)
})
