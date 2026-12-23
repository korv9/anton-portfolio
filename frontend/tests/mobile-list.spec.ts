/** The mobile list has to show the ads for every grouping, also those without subgroups. */
import { test, expect } from './test'
import { board } from './job-board-helpers'

for (const params of ['group=seniority', 'sub=none', 'group=role'])
  test(`mobile list shows ads with ${params}`, async ({ page }) => {
    await page.setViewportSize({ width: 390, height: 844 })
    await board(page, `#jobbricks?tab=ads&${params}`)
    await expect(
      page.locator('.jb-mobile-surface .jb-card').first(),
    ).toBeVisible()
  })
