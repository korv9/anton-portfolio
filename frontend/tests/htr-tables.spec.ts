import { test, expect } from './test'

test('Other projects links to HTR Tables and interactive sections work', async ({
  page,
  isMobile,
}) => {
  await page.goto('/#projects')
  const card = page.locator('.hub-card', { hasText: 'HTR Tables' })
  await expect(card).toBeVisible()
  await card.click()

  await expect(page).toHaveURL(/#htr-tables$/)
  const root = page.locator('#htr-tables')
  await expect(root).toBeVisible()

  // Light archival ground harmonized with Warm Espresso ink
  await expect(root).toHaveCSS('background-color', 'rgb(252, 251, 249)')
  await expect(root).toHaveCSS('color', 'rgb(26, 21, 18)')

  // 02 Document viewer layers & cell inspection
  const doc = page.locator('#htr-document')
  await expect(doc.locator('svg polygon').first()).toBeVisible()
  await doc.getByRole('button', { name: /^(Flags|Flaggor)$/i }).click()
  await doc.getByRole('button', { name: /^(Cells|Celler)$/i }).click()

  // 03 "29 or 27?" challenge
  await page.getByRole('button', { name: '1850 Juni 29' }).click()
  await expect(page.locator('.htr-challenge-reveal')).toContainText(
    'Swedish Lion',
  )

  // 04 Pipeline explorer code + visual redaction + export output
  await page.getByRole('button', { name: /5\. (Redact|Maskera)/i }).click()
  await expect(page.locator('.htr-code-wrap')).toContainText('ht.redact_cells')
  await expect(page.locator('.htr-output-pre')).toContainText('[MASKERAD]')
  await expect(
    page.locator('.htr-redact-preview img[src*="redacted_after.jpg"]'),
  ).toBeVisible()
  await page.getByRole('button', { name: /6\. (Export|Exportera)/i }).click()
  await expect(page.locator('.htr-code-wrap')).toContainText(
    'page.write.parquet',
  )
  await expect(page.locator('.htr-output-pre')).toContainText('PcGts')

  // 05 Traceability table click updates selected row
  const row8 = page.locator('#htr-traceability tbody tr').nth(7)
  await row8.click()
  await expect(row8).toHaveAttribute('aria-selected', 'true')

  // 06 Evaluation figures & lightbox
  await expect(page.locator('#htr-evaluation')).toContainText('64.1%')
  await expect(page.locator('#htr-evaluation')).toContainText('51.8%')

  // Zero horizontal overflow at desktop and narrow viewports
  if (!isMobile) {
    for (const width of [320, 768, 1440]) {
      await page.setViewportSize({ width, height: 900 })
      const overflow = await page.evaluate(
        () =>
          document.documentElement.scrollWidth -
          document.documentElement.clientWidth,
      )
      expect(overflow, `overflow at ${width}px`).toBeLessThanOrEqual(1)
    }
  }
})
