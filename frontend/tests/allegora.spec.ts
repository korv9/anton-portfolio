/**
 * Allegora with /api/* mocked and the corpus served from small fixtures (workers-ai-fixtures.ts):
 * a question streams a draft, then the checked answer and its fable, with the sources beside.
 */
import { test, expect } from './test'
import {
  LAW,
  serveExports,
  sse,
  vectorNear,
  VERIFIED,
} from './workers-ai-fixtures'

test('a question streams a draft, then the checked answer and its fable, sources beside', async ({
  page,
}) => {
  const requested = await serveExports(page)
  let embedded = 0
  await page.route('**/api/embed', (route) => {
    embedded++
    return route.fulfill({ json: { vector: vectorNear(0) } })
  })
  const asked: { question: string; history: unknown[] }[] = []
  let stream: [string, unknown][] = VERIFIED.slice(0, 3)
  await page.route('**/api/ask', (route) => {
    asked.push(route.request().postDataJSON())
    return route.fulfill({
      headers: { 'Content-Type': 'text/event-stream' },
      body: sse(stream),
    })
  })
  await page.goto('/#fraga-lagen')
  await expect(page.getByRole('heading', { level: 1 })).toHaveText('ALLEGORA')
  await expect(page.getByText('Not legal advice')).toBeVisible()
  await expect(page.locator('.lq-examples button')).toHaveCount(1)
  await expect(page.locator('.lq-thread')).toHaveCount(0)
  const box = page.getByLabel('Your question')

  // Mid-stream: the found paragraphs and a draft marked as one, with no ✓ and no ids.
  await box.fill('Vem omfattas av lagen?')
  await page.getByRole('button', { name: 'Ask', exact: true }).click()
  await expect(box).toHaveValue('')
  await expect(page.locator('.lq-ask')).toHaveText('Vem omfattas av lagen?')
  await expect(page.locator('.lq-draft')).toContainText(
    'Draft, not checked yet',
  )
  await expect(page.locator('.lq-draft .lq-answer')).toHaveText(
    'Det gäller "Fixture paragraph 1."',
  )
  await expect(page.locator('.lq-quote')).toHaveCount(0)
  await expect(page.locator('.lq-steps')).toContainText('Found 8 paragraphs')

  // The whole stream: the checked answer leads with its ✓, the fable follows it.
  stream = VERIFIED
  await box.fill('Och lärlingar?')
  await page.getByRole('button', { name: 'Ask', exact: true }).click()
  const turn = page.locator('.lq-turn').nth(1)
  await expect(turn.locator('.lq-quote')).toContainText(
    '✓ checked word for word',
  )
  await expect(turn.locator('.lq-draft')).toHaveCount(0)
  await expect(turn.locator('.lq-allegory p')).toHaveText([
    'En räv och en hare arbetade i samma verkstad.',
    'Sensmoral: regeln gäller alla.',
  ])
  const order = await turn.evaluate((el) =>
    [...el.querySelectorAll('.lq-answer, .lq-allegory')].map(
      (n) => n.className,
    ),
  )
  expect(order).toEqual(['lq-answer', 'lq-allegory'])
  await expect(turn.locator('.lq-steps')).toContainText(
    'Checked word for word ✓',
  )
  // The first turn was never checked, so it is not sent as history.
  expect(asked[1]).toEqual({ question: 'Och lärlingar?', history: [] })
  // Swedish law is searched by the Worker: the browser loads no corpus and embeds nothing.
  expect(requested).not.toContain('sfs/meta.json')
  expect(embedded).toBe(0)

  // On a wide screen the sources stand beside the conversation, and a quote leads there.
  const panel = page.locator('.lq-panel')
  await expect(panel).toBeVisible()
  await expect(page.locator('.lq-law')).toHaveCount(0)
  await expect(panel).toContainText('Law text as of 2026-10-14')
  await expect(panel.locator('.lq-passages li:visible')).toHaveCount(3)
  await turn.locator('.lq-quote button').click()
  await expect(panel.locator('.lq-passages li:visible')).toHaveCount(8)
  await expect(panel.locator(`li[id$="-${LAW[0].id}"]`)).toBeFocused()

  // A follow-up sends the checked turn's question as history, never its answer.
  await box.fill('Och praktikanter?')
  await page.getByRole('button', { name: 'Ask', exact: true }).click()
  await expect(page.locator('.lq-turn')).toHaveCount(3)
  await expect.poll(() => asked.length).toBe(3)
  expect(asked[2].history).toEqual([{ question: 'Och lärlingar?' }])

  // A draft that fails the check is taken away; the owl says why.
  stream = [
    ...VERIFIED.slice(0, 3),
    ['result', { status: 'unverified' }],
    ['done', {}],
  ]
  await box.fill('Och chefer?')
  await page.getByRole('button', { name: 'Ask', exact: true }).click()
  const failed = page.locator('.lq-turn').nth(3)
  await expect(
    failed.getByText(
      'The answer could not be verified against the legal text.',
    ),
  ).toBeVisible()
  await expect(failed).toContainText(
    'Moral: Whoever does not know should not pretend to.',
  )
  await expect(failed.locator('.lq-draft')).toHaveCount(0)
  await expect(failed.locator('.lq-steps')).toContainText('Failed the check')

  // The visitor's questions for the day are spent: the turn gets the allowance's reply instead.
  await page.unroute('**/api/ask')
  await page.route('**/api/ask', (route) =>
    route.fulfill({ status: 429, json: { reason: 'limit' } }),
  )
  await box.fill('En till?')
  await page.getByRole('button', { name: 'Ask', exact: true }).click()
  await expect(page.locator('.lq-turn').nth(4)).toContainText(
    "Sorry, Anton can't afford to provide more tokens today.",
  )

  // The AI Act is still reached by its address. Without examples it invites a question.
  await page.goto('/#fraga-lagen?korpus=ai-act')
  await expect(page.locator('.lq-examples')).toHaveCount(0)
})
