import { expect, test } from '@playwright/test'

test.describe('Shared EntityPreview, redesigned detail views & Data Platform pipeline', () => {
  test.beforeEach(async ({ page }) => {
    await page.addInitScript(() => {
      try {
        localStorage.setItem('site_lang', 'en')
        localStorage.setItem('lang', 'en')
      } catch {
        // ignore storage errors
      }
    })
  })

  test('Employer preview opens from discovery, dismisses on Escape, and escalates to redesigned profile', async ({
    page,
  }) => {
    await page.setViewportSize({ width: 1440, height: 900 })
    await page.goto('/#jobbricks?tab=employers', { waitUntil: 'networkidle' })
    const search = page.getByPlaceholder(/Company, city/i)
    await expect(search).toBeVisible()
    await search.fill('SAAB')
    await page.waitForTimeout(700)

    // Click the visible SAAB brick on canvas
    await page.mouse.click(630, 340)
    const dialog = page.locator('dialog.ep-dialog[open]')
    await expect(dialog).toBeVisible()
    await expect(dialog.getByRole('heading', { name: /SAAB/i })).toBeVisible()

    // Escape closes preview and preserves search filter
    await page.keyboard.press('Escape')
    await expect(dialog).toBeHidden()
    await expect(search).toHaveValue('SAAB')

    // Re-open and escalate to full Employer Profile
    await page.mouse.click(630, 340)
    await expect(dialog).toBeVisible()
    await dialog.getByRole('button', { name: /View employer profile/i }).click()

    await expect(page.locator('#ja-dossier-title')).toContainText(/SAAB/i)
    await expect(
      page.getByText(/Company information and sources/i),
    ).toBeVisible()
    await expect(page.getByText(/Chance of a new ad in 60 days/i)).toHaveCount(
      0,
    )
  })

  test('Upcoming contracts opens ContractPreview and full Contract Detail puts title above facts', async ({
    page,
  }) => {
    await page.setViewportSize({ width: 1440, height: 900 })
    await page.goto('/#jobbricks?tab=upcoming&uview=contracts', {
      waitUntil: 'networkidle',
    })
    await page.waitForTimeout(900)

    // Click first visible contract brick on canvas
    await page.mouse.click(500, 200)
    const dialog = page.locator('dialog.ep-dialog[open]')
    await expect(dialog).toBeVisible()

    // Escalate to full contract details
    await dialog.getByRole('button', { name: /View contract details/i }).click()
    const title = page.locator('#ja-upcoming-detail-title')
    const facts = page.locator('aside.ja-facts')
    await expect(title).toBeVisible()
    await expect(facts).toBeVisible()

    // Verify title is NOT pushed below metadata/buttons on desktop
    const titleBox = await title.boundingBox()
    const factsBox = await facts.boundingBox()
    expect(titleBox).not.toBeNull()
    expect(factsBox).not.toBeNull()
    expect(titleBox!.y).toBeLessThanOrEqual(factsBox!.y + 24)
    await expect(page.getByText(/Source & procurement metadata/i)).toBeVisible()
  })

  test('Data Platform interactive pipeline switches stages and Follow a vacancy navigates to inspector', async ({
    page,
  }) => {
    await page.setViewportSize({ width: 1440, height: 900 })
    await page.goto('/#platform', { waitUntil: 'networkidle' })

    const tablist = page.locator('.dp-pipe-bar[role="tablist"]')
    await expect(tablist).toBeVisible()
    await tablist.getByRole('tab', { name: /Silver/i }).click()
    await expect(
      page.locator('.dp-pipe-panel').getByRole('heading', { name: /Silver/i }),
    ).toBeVisible()

    await tablist.getByRole('tab', { name: /Gold/i }).click()
    await expect(
      page.locator('.dp-pipe-panel').getByRole('heading', { name: /Gold/i }),
    ).toBeVisible()

    // Follow a vacancy form navigates to Record inspector
    await page
      .getByRole('searchbox', { name: /Job advertisement ID/i })
      .fill('31856567')
    await page.getByRole('button', { name: /Trace vacancy/i }).click()
    await expect(page).toHaveURL(/view=inspect/)
  })

  test('Data Platform mobile layout has zero horizontal overflow at 390px', async ({
    page,
  }) => {
    await page.setViewportSize({ width: 390, height: 844 })
    await page.goto('/#platform', { waitUntil: 'networkidle' })
    await expect(page.locator('.dp-pipe-bar')).toBeVisible()
    const overflow = await page.evaluate(
      () => document.documentElement.scrollWidth > window.innerWidth,
    )
    expect(overflow).toBe(false)
  })

  test('Ad detail puts original advertisement in first 390px mobile viewport and folds secondary info below', async ({
    page,
  }) => {
    await page.setViewportSize({ width: 390, height: 844 })
    await page.goto('/#jobbricks?tab=ads&place=sverige&ad=31740564', {
      waitUntil: 'networkidle',
    })
    const lead = page.locator('.ja-ad-body .ja-lead')
    await expect(lead).toBeVisible()
    const box = await lead.boundingBox()
    expect(box).not.toBeNull()
    expect(box!.y).toBeLessThan(340)

    // No unnecessary headings or generic filler copy
    await expect(page.getByRole('heading', { name: /^The ad$/i })).toHaveCount(
      0,
    )
    await expect(
      page.getByText(/The ad does not separate required from nice to have/i),
    ).toHaveCount(0)

    // Secondary sections sit below the ad and are collapsed by default
    const folds = page.locator('.ja-ad-secondary details.ja-fold')
    const foldCount = await folds.count()
    expect(foldCount).toBeGreaterThan(0)
    for (let i = 0; i < foldCount; i++) {
      await expect(folds.nth(i)).not.toHaveAttribute('open', '')
    }

    // Actions remain accessible and toggle cleanly
    const saveBtn = page.getByRole('button', { name: /^Save$/i })
    await expect(saveBtn).toBeVisible()
    await saveBtn.click()
    await expect(saveBtn).toHaveAttribute('aria-pressed', 'true')

    const overflow = await page.evaluate(
      () => document.documentElement.scrollWidth > window.innerWidth,
    )
    expect(overflow).toBe(false)
  })
})
