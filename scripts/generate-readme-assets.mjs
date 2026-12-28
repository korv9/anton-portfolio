/**
 * Reusable README visual asset generator for anton-portfolio (jobBricks, Data Platform, HTR Tables).
 *
 * Usage (with local Vite dev server running at http://127.0.0.1:5173 with VITE_DELIVERY_MODE=local):
 *   node scripts/generate-readme-assets.mjs
 *
 * Produces optimized PNG screenshots and one animated GIF of the interactive brick map
 * under `docs/figures/readme/` using real public local data and isolated synthetic user state.
 */
import { execFileSync } from 'node:child_process'
import fs from 'node:fs'
import path from 'node:path'
import { chromium } from '@playwright/test'

const CONFIG = {
  baseUrl: process.env.BASE_URL || 'http://127.0.0.1:5173',
  outDir: path.resolve('docs/figures/readme'),
  tmpVideoDir: path.resolve('tmp/readme_video'),
  viewport: { width: 1440, height: 900 },
  deviceScaleFactor: 1,
  ffmpegBin: process.env.FFMPEG_BIN || 'ffmpeg',
  syntheticStack: 'Python,SQL,PySpark,Azure,Databricks,Power BI,Git',
}

fs.mkdirSync(CONFIG.outDir, { recursive: true })
fs.mkdirSync(CONFIG.tmpVideoDir, { recursive: true })

async function waitForReady(page, extraMs = 700) {
  await page.waitForLoadState('networkidle')
  await page.evaluate(() => document.fonts?.ready)
  await page.waitForTimeout(extraMs)
  // Ensure English UI if toggle shows "English"
  const langBtn = page.locator('header button:has-text("English")').first()
  if ((await langBtn.count()) > 0 && (await langBtn.isVisible())) {
    await langBtn.click()
    await page.waitForTimeout(350)
  }
  // Move pointer to neutral corner to avoid accidental hover tooltips
  await page.mouse.move(4, 4)
  await page.waitForTimeout(150)
}

async function capture(page, route, filename, afterReady) {
  await page.goto(`${CONFIG.baseUrl}/${route}`, { waitUntil: 'networkidle' })
  await waitForReady(page, 800)
  if (afterReady) {
    await afterReady(page)
    await page.mouse.move(4, 4)
    await page.waitForTimeout(250)
  }
  const outPath = path.join(CONFIG.outDir, filename)
  await page.screenshot({ path: outPath, fullPage: false, type: 'png' })
  const kb = (fs.statSync(outPath).size / 1024).toFixed(1)
  console.log(`[ok] ${filename} (${kb} KB) <- ${route}`)
  return outPath
}

async function run() {
  const execPath = process.env.PLAYWRIGHT_CHROMIUM_PATH || undefined
  const browser = await chromium.launch({ executablePath: execPath, headless: true })
  const errors = []

  try {
    // 1. Standard isolated desktop context (zero auth, zero cookies, English UI)
    const ctx = await browser.newContext({
      viewport: CONFIG.viewport,
      deviceScaleFactor: CONFIG.deviceScaleFactor,
      locale: 'en-US',
    })
    const page = await ctx.newPage()
    page.on('pageerror', (e) => errors.push(e.message))

    // Force English via localStorage before first navigation
    await page.addInitScript(() => {
      try {
        localStorage.setItem('site_lang', 'en')
        localStorage.setItem('lang', 'en')
      } catch {}
    })

    // Capture raw homepage for 01-portfolio-overview composition
    await capture(page, '#start', '_raw-home.png')

    // 02 — jobBricks Hero (interactive brick map grouped by role family)
    await capture(
      page,
      '#jobbricks?tab=ads&view=map&place=sverige&group=role',
      '02-jobbricks-hero.png',
      async (p) => {
        await p.waitForSelector('canvas', { timeout: 10000 }).catch(() => {})
        await p.waitForTimeout(900)
      },
    )

    // 03 — Job Discovery (expanded real Data Engineering vacancy)
    await capture(
      page,
      '#jobbricks?tab=ads&place=sverige&role=data_engineering&ad=31740564',
      '03-job-discovery.png',
      async (p) => {
        await p.waitForTimeout(800)
      },
    )

    // 05 — CV & Technology Matching (synthetic stack + matched vacancy showing matched vs missing skills)
    await capture(
      page,
      `#jobbricks?tab=ads&place=sverige&stack=${encodeURIComponent(CONFIG.syntheticStack)}&ad=31740564`,
      '05-cv-matching.png',
      async (p) => {
        await p.waitForTimeout(800)
      },
    )

    // 06 — Filters (Data Engineering + Stockholm + Python, SQL with filter sidebar open)
    await capture(
      page,
      '#jobbricks?tab=ads&view=map&role=data_engineering&place=Stockholms%20l%C3%A4n&skill=Python,SQL',
      '06-filters.png',
      async (p) => {
        await p.waitForTimeout(800)
      },
    )

    // 07 — Employer Intelligence (populated real public employer dossier)
    await capture(
      page,
      '#jobbricks?tab=employers&employer=5565830964',
      '07-employer-intelligence.png',
      async (p) => {
        await p.waitForTimeout(900)
      },
    )

    // 08 — Public Procurement & Upcoming Opportunities
    await capture(
      page,
      '#jobbricks?tab=upcoming',
      '08-public-procurement.png',
      async (p) => {
        await p.waitForTimeout(900)
      },
    )

    // 10 — Data Platform Hero
    await capture(page, '#platform', '10-data-platform-hero.png', async (p) => {
      await p.waitForTimeout(900)
    })

    // 11 — Data Sources
    await capture(page, '#platform?view=sources', '11-data-sources.png', async (p) => {
      await p.waitForTimeout(800)
    })

    // 12 — Medallion & Lineage
    await capture(page, '#platform?view=lineage', '12-medallion-lineage.png', async (p) => {
      await p.waitForTimeout(1000)
    })

    // 15 — Data Quality
    await capture(page, '#platform?view=quality', '15-data-quality.png', async (p) => {
      await p.waitForTimeout(800)
    })

    // 16 — Observability (Pipeline runs)
    await capture(page, '#platform?view=runs', '16-observability.png', async (p) => {
      await p.waitForTimeout(800)
    })

    // 18 — HTR Tables interactive demonstration
    await capture(page, '#htr-tables', '18-htr-tables.png', async (p) => {
      await p.waitForTimeout(1000)
    })

    await ctx.close()

    // 2. Isolated synthetic context for 09 — Personal Job Search (Profile & saved stack)
    const synCtx = await browser.newContext({
      viewport: CONFIG.viewport,
      deviceScaleFactor: CONFIG.deviceScaleFactor,
      locale: 'en-US',
    })
    const synPage = await synCtx.newPage()
    await synPage.addInitScript(() => {
      try {
        localStorage.setItem('site_lang', 'en')
        localStorage.setItem('lang', 'en')
      } catch {}
    })
    await capture(
      synPage,
      `#jobbricks?tab=profile&stack=${encodeURIComponent(CONFIG.syntheticStack)}`,
      '09-personal-job-search.png',
      async (p) => {
        await p.waitForTimeout(700)
      },
    )
    await synCtx.close()

    // 3. Real Playwright video recording for 04 — Interactive Brick Map GIF (optimized < 3 MB)
    const recCtx = await browser.newContext({
      viewport: { width: 1200, height: 720 },
      locale: 'en-US',
      recordVideo: { dir: CONFIG.tmpVideoDir, size: { width: 1200, height: 720 } },
    })
    const recPage = await recCtx.newPage()
    await recPage.addInitScript(() => {
      try {
        localStorage.setItem('site_lang', 'en')
        localStorage.setItem('lang', 'en')
      } catch {}
    })
    await recPage.goto(`${CONFIG.baseUrl}/#jobbricks?tab=ads&view=map&place=sverige&group=role`, {
      waitUntil: 'networkidle',
    })
    await waitForReady(recPage, 900)
    // Regroup: Role family -> Employer industry -> Seniority -> Role family
    for (const label of ['Employer industry', 'Seniority', 'Role family']) {
      const btn = recPage.locator(`button:has-text("${label}")`).first()
      if ((await btn.count()) > 0 && (await btn.isVisible())) {
        await btn.click()
        await recPage.waitForTimeout(1500)
      }
    }
    const video = recPage.video()
    await recCtx.close()
    const webmPath = await video.path()
    const gifPath = path.join(CONFIG.outDir, '04-interactive-brick-map.gif')
    const palettePath = path.join(CONFIG.tmpVideoDir, 'palette.png')

    execFileSync(CONFIG.ffmpegBin, [
      '-y',
      '-ss', '1.6',
      '-t', '6.25',
      '-i', webmPath,
      '-vf', 'fps=8,scale=900:-1:flags=lanczos,palettegen=stats_mode=diff:max_colors=48',
      palettePath,
    ], { stdio: 'ignore' })
    execFileSync(CONFIG.ffmpegBin, [
      '-y',
      '-ss', '1.6',
      '-t', '6.25',
      '-i', webmPath,
      '-i', palettePath,
      '-lavfi', 'fps=8,scale=900:-1:flags=lanczos[x];[x][1:v]paletteuse=dither=none',
      gifPath,
    ], { stdio: 'ignore' })
    const gifMb = (fs.statSync(gifPath).size / (1024 * 1024)).toFixed(2)
    console.log(`[ok] 04-interactive-brick-map.gif (${gifMb} MB)`)
  } finally {
    await browser.close()
    fs.rmSync(CONFIG.tmpVideoDir, { recursive: true, force: true })
    fs.rmSync(path.join(CONFIG.outDir, '_raw-home.png'), { force: true })
  }

  console.log(`Console errors: ${errors.length}`)
  if (errors.length) console.log(errors)
}

run().catch((err) => {
  console.error(err)
  process.exit(1)
})
