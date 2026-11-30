/**
 * When does a law arrive? (#lag-ankomst): a KPI head and five sections, each figure read from the
 * committed ai-act files at load time. Checks the page against the JSON, not against typed-in numbers.
 */
import { test, expect } from './test'

const SECTIONS = [
  'aiclock-question',
  'aiclock-jobs',
  'aiclock-riksdag',
  'aiclock-lags',
  'aiclock-law',
]

test('the AI Act clock shows its sections with figures from the data @mobile', async ({
  page,
  request,
}) => {
  const errors: string[] = []
  page.on('pageerror', (e) => errors.push(e.message))
  await page.goto('/#lag-ankomst')
  await expect(page.locator('h1')).toHaveText('When does a law arrive?')
  for (const id of SECTIONS)
    await expect(page.locator(`#${id} h2`)).toBeVisible()

  const get = async (path: string) =>
    (await request.get(`/data/ai-act/${path}`)).json()
  const diffusion = await get('diffusion.json')
  const speeches = await get('politics/summary.json')
  const act = await get('summary.json')

  // The KPI row reads the lag test and the speech count from the files.
  const sig = diffusion.lags.filter(
    (x: { placebo_p: number | null }) =>
      x.placebo_p !== null && x.placebo_p <= 0.05,
  ).length
  expect(sig).toBe(
    diffusion.diagnostics.primary.p_at_most_0_05 +
      diffusion.diagnostics.amended.p_at_most_0_05,
  )
  // The KPI counts one test per corpus, term list, term, language and milestone month.
  type Row = Record<string, string | number | null>
  const distinct = new Map<string, Row>()
  for (const x of diffusion.lags as Row[])
    if (x.placebo_p !== null) {
      const key = [
        'corpus',
        'term_list',
        'term_id',
        'language',
        'milestone_month',
      ]
        .map((k) => x[k])
        .join('|')
      if (!distinct.has(key)) distinct.set(key, x)
    }
  const distinctSig = [...distinct.values()].filter(
    (x) => (x.placebo_p as number) <= 0.05,
  ).length
  const kpis = page.locator('.page-head-kpis')
  await expect(kpis).toContainText(`${distinctSig} / ${distinct.size}`)
  await expect(kpis).toContainText(String(speeches.counts.ai_act_speeches))
  await expect(page.locator('#aiclock-question li')).toHaveCount(
    diffusion.milestones.length,
  )
  // Legends only; the article count sits in the folded method.
  await expect(page.locator('.ac-finding')).toHaveCount(0)
  await expect(page.locator('details.page-method')).toContainText(
    `${act.counts.articles_changed} of the Act’s ${act.counts.articles} articles`,
  )

  // Swedish copy through l().
  await page.goto('/?lang=sv#lag-ankomst')
  await expect(page.locator('h1')).toHaveText('När kommer en lag fram?')
  expect(errors).toEqual([])
})

test('the English address leads to the clock', async ({ page, isMobile }) => {
  test.skip(isMobile, 'routing is the same on a phone')
  await page.goto('/#ai-act-clock')
  await expect(page).toHaveURL(/#lag-ankomst$/)
  await expect(page.locator('#aiclock-jobs h2')).toBeVisible()
})
