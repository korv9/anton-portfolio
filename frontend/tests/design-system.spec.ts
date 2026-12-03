import { test, expect } from './test'

test('the homepage keeps the signature, name scale, placement and palette', async ({
  page,
  isMobile,
}) => {
  test.skip(isMobile, 'checks the protected desktop composition')
  await page.setViewportSize({ width: 1440, height: 900 })
  await page.emulateMedia({ reducedMotion: 'reduce' })
  await page.goto('/#start')
  const name = page.locator('.home-name')
  await expect(name).toHaveCSS('font-size', '64px')
  await expect(name).toHaveCSS('color', 'rgb(241, 239, 231)')
  const centre = await page.evaluate(
    () => document.documentElement.clientWidth / 2,
  )
  const bounds = (await name.boundingBox())!
  expect(bounds.x + bounds.width / 2).toBeCloseTo(centre, 0)
  // The signature, 440 px wide and lifted 24 px above the centre; the name overlaps it by 8 px.
  const signature = (await page.locator('.home-signature').boundingBox())!
  expect(signature.width).toBeCloseTo(440, 0)
  expect(signature.x + signature.width / 2).toBeCloseTo(centre, 0)
  expect(signature.y + signature.height / 2).toBeCloseTo(450 - 24, 0)
  expect(signature.y + signature.height - bounds.y).toBeCloseTo(8, 0)
  await expect(page.locator('.home-role')).toHaveCSS(
    'color',
    'rgb(155, 150, 140)',
  )
})
