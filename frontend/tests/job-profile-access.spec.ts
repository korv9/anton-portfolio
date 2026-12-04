import { existsSync } from 'node:fs'
import { mkdir, rmdir, unlink, writeFile } from 'node:fs/promises'
import { randomUUID } from 'node:crypto'
import { resolve } from 'node:path'
import { test, expect } from './test'

test('Vite denies private filesystem artifacts', async ({ page }) => {
  const dir = resolve('.research')
  const existed = existsSync(dir)
  await mkdir(dir, { recursive: true })
  const path = resolve(dir, `job-profile-probe-${randomUUID()}.json`)
  const marker = 'PRIVATE_TEST_MARKER_' + randomUUID()
  await writeFile(path, JSON.stringify({ marker }), { flag: 'wx' })
  try {
    const raw = await page.request.get('/@fs/' + path.replaceAll('\\', '/'))
    expect(raw.status()).toBe(403)
    expect((await raw.text()).includes(marker)).toBe(false)
  } finally {
    await unlink(path).catch(() => {})
    if (!existed) await rmdir(dir).catch(() => {})
  }
})
