import { test, expect } from './test'
test.use({ language: null })
test('the site opens in English and the toggle switches it to Swedish', async ({
  page,
}) => {
  await page.goto('/#start')
  await expect(page.locator('html')).toHaveAttribute('lang', 'en')
  const toggle = page.locator('main .language-toggle')
  await expect(toggle).toHaveText('Svenska')
  await toggle.click()
  await expect(page.locator('html')).toHaveAttribute('lang', 'sv')
  await expect(page).toHaveURL(/[?&]lang=sv/)
  await expect(page.locator('main .language-toggle')).toHaveText('English')
  await expect(page.locator('.skip-link')).toHaveText('Hoppa till innehåll')
  await expect(page.getByText('Hej, jag heter Anton').first()).toBeAttached()
})
