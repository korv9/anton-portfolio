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

  // Detect grid: layers + paired code snippet
  const doc = page.locator('#htr-document')
  await expect(doc.locator('.htr-code-wrap')).toContainText('ledger.read_page')
  await expect(doc.locator('svg polygon').first()).toBeVisible()
  await doc.getByRole('button', { name: /^(Flags|Flaggor)$/i }).click()
  await doc.getByRole('button', { name: /^(Cells|Celler)$/i }).click()

  // Crop & read: code snippet + "29 or 27?" challenge
  await expect(page.locator('#htr-handwriting .htr-code-wrap')).toContainText(
    'ht.crop_cell',
  )
  await page.getByRole('button', { name: '1850 Juni 29' }).click()
  await expect(page.locator('.htr-challenge-reveal')).toContainText(
    'Swedish Lion',
  )

  // Structured columns & rows table + paired export code
  await expect(page.locator('#htr-traceability .htr-code-wrap')).toContainText(
    'page.write.parquet',
  )
  const row8 = page.locator('#htr-traceability tbody tr').nth(7)
  await row8.click()
  await expect(row8).toHaveAttribute('aria-selected', 'true')

  // Visual PII redaction + code snippet + Before/After toggle
  const red = page.locator('#htr-redaction')
  await expect(red.locator('.htr-code-wrap')).toContainText('ht.redact_cells')
  await expect(red.locator('.htr-output-pre')).toContainText('[MASKERAD]')
  await expect(red.locator('img[src*="redacted_after.jpg"]')).toBeVisible()
  await red.getByRole('button', { name: /^Original$/i }).click()
  await expect(red.locator('img[src*="redacted_before.jpg"]')).toBeVisible()

  // Evaluation metrics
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
