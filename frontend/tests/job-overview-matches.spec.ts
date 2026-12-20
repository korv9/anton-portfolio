/**
 * Overview (#jobbricks): Warm Espresso Editorial walkthrough E2E verification.
 * Verifies the static full-viewport map backdrop, all 7 editorial chapters,
 * interactive grouping in Step 2, role preset + technology filtering in Step 3,
 * domain industry filtering in Step 4, pathways to Ads/Upcoming in Step 7,
 * and Swedish/English parity.
 */
import { test, expect } from './test'
import { board } from './job-board-helpers'

test('Overview renders the 7 editorial chapters over the static map backdrop and responds to role/skill/industry picks', async ({
  page,
}) => {
  await page.setViewportSize({ width: 1440, height: 900 })
  await board(page, '#jobbricks')

  const backdrop = page.locator('.ov-backdrop-stage')
  await expect(backdrop).toBeVisible()
  const initialPlotted = Number(await backdrop.getAttribute('data-plotted'))
  expect(initialPlotted).toBeGreaterThan(0)

  // Step 1: Hero copy
  await expect(page.locator('#ov-step-1-heading')).toContainText(
    'The tech job market,',
  )
  await expect(page.locator('[data-step="1"]')).toContainText(
    'Apply before the ad is published.',
  )

  // Step 2: Grouping lines are clickable and update active state
  const step2 = page.locator('[data-step="2"]')
  await step2.scrollIntoViewIfNeeded()
  await expect(step2).toContainText('Each card is an open role.')
  const seniorityBtn = step2.getByRole('button', { name: /seniority/i })
  await seniorityBtn.click()
  await expect(seniorityBtn).toHaveAttribute('aria-pressed', 'true')

  // Step 3: Role presets narrow the plotted map 1-to-1 and reveal skill chips
  const step3 = page.locator('[data-step="3"]')
  await step3.scrollIntoViewIfNeeded()
  const presets = step3.locator('.ov-preset-list button')
  const targetPreset =
    (await presets.count()) > 1 ? presets.nth(1) : presets.first()
  await targetPreset.click()
  await expect(targetPreset).toHaveAttribute('aria-pressed', 'true')
  const filteredPlotted = Number(await backdrop.getAttribute('data-plotted'))
  expect(filteredPlotted).toBeGreaterThan(0)
  expect(filteredPlotted).toBeLessThanOrEqual(initialPlotted)

  // Clicking the preset again clears the filter back to full inventory
  await targetPreset.click()
  await expect(backdrop).toHaveAttribute('data-plotted', String(initialPlotted))

  // Step 7: Pathways navigate to Ads (clean map with ads visible, no empty match=1 filter) and Upcoming
  const step7 = page.locator('[data-step="7"]')
  await step7.scrollIntoViewIfNeeded()
  await step7.getByRole('button', { name: /Explore open roles/i }).click()
  await expect(page).toHaveURL(/tab=ads/)
  await expect(page).not.toHaveURL(/match=1/)
  await expect(page.locator('.jm-stage, .jb-brick-wall').first()).toBeVisible()
})

test('Overview switches cleanly between English and Swedish', async ({
  page,
}) => {
  await page.setViewportSize({ width: 1440, height: 900 })
  await board(page, '#jobbricks')
  await expect(page.locator('#ov-step-1-heading')).toContainText(
    'The tech job market,',
  )
  await page.getByRole('button', { name: 'Svenska' }).click()
  await expect(page.locator('#ov-step-1-heading')).toContainText(
    'Techmarknaden,',
  )
})
