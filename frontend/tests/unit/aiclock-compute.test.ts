/** The AI Act clock's figures: yearly shares, the lag test with its distinct and adjusted counts, the law's changes. */
import test from 'node:test'
import assert from 'node:assert/strict'
import { readFileSync } from 'node:fs'
import {
  amendedArticles,
  benjaminiHochberg,
  distinctLags,
  jobYears,
  lagTest,
  speechYears,
  type Diffusion,
  type Lag,
} from '../../src/aiclock/compute.ts'

test('job shares per year pool the months of one term', () => {
  const row = (
    month: string,
    term_id: string,
    mention_count: number,
    ads: number,
  ) => ({
    month,
    term_id,
    mention_count,
    ads,
    share_rolling_3m: null,
  })
  const years = jobYears(
    [
      row('2024-01', 'ai', 1, 100),
      row('2024-02', 'ai', 3, 100),
      row('2025-01', 'ai', 2, 10),
      row('2024-01', 'x', 9, 9),
    ],
    'ai',
  )
  assert.deepEqual(years, [
    { year: '2024', hits: 4, ads: 200, months: 2, share: 0.02 },
    { year: '2025', hits: 2, ads: 10, months: 1, share: 0.2 },
  ])
})

test('speech counts per year add the months', () => {
  const years = speechYears([
    { month: '2024-01', speeches: 10, ai_speeches: 1, ai_act_speeches: 0 },
    { month: '2024-05', speeches: 30, ai_speeches: 3, ai_act_speeches: 1 },
  ])
  assert.deepEqual(years, [
    { year: '2024', speeches: 40, ai: 4, act: 1, share: 0.1 },
  ])
})

const lag = (over: Partial<Lag>): Lag => ({
  corpus: 'job_ads',
  term_list: 'primary',
  term_id: 'ai_byran',
  language: 'sv',
  milestone_id: 'm',
  milestone_month: '2026-07',
  lag_months: 1,
  adoption_month: '2026-08',
  placebo_p: 0.01,
  window_matches: 20,
  ...over,
})

test('milestones in one month count once, and Benjamini-Hochberg is a step-up', () => {
  const lags = [
    lag({ milestone_id: 'a' }),
    lag({ milestone_id: 'b', placebo_p: 0.02 }),
    lag({ milestone_id: 'c', term_list: 'amended' }),
    lag({ milestone_id: 'd', milestone_month: '2024-08' }),
  ]
  assert.deepEqual(
    distinctLags(lags).map((l) => l.milestone_id),
    ['a', 'c', 'd'],
  )
  assert.equal(benjaminiHochberg([0.01, 0.04, 0.5]), 1)
  assert.equal(benjaminiHochberg([0.04, 0.04]), 2)
  assert.equal(benjaminiHochberg([]), 0)
})

test('the lag test separates censored, thin and solid lags and counts distinct tests', () => {
  const d: Diffusion = {
    milestones: [],
    corpora: [],
    terms: [{ term_id: 'ai_byran', term_sv: 'ai-byrån' }],
    amended_terms: [],
    diagnostics: {
      tests: 5,
      placebo_rounds: 200,
      few_matches: 5,
      primary: { tests: 5, p_at_most_0_05: 3 },
      amended: { tests: 0, p_at_most_0_05: 0 },
    },
    lags: [
      lag({ milestone_id: 'a' }),
      lag({ milestone_id: 'b' }),
      lag({
        milestone_id: 'c',
        milestone_month: '2024-08',
        window_matches: 2,
        corpus: 'riksdag',
      }),
      lag({ milestone_id: 'd', milestone_month: '2025-02', placebo_p: 0.5 }),
      lag({
        milestone_id: 'e',
        milestone_month: '2025-08',
        lag_months: null,
        placebo_p: null,
      }),
    ],
  }
  const t = lagTest(d)
  assert.deepEqual(
    [t.total, t.censored, t.tested, t.sig, t.notSig],
    [5, 1, 4, 3, 1],
  )
  assert.deepEqual(
    [t.solid, t.thin, t.thinCorpora, t.solidTerms],
    [2, 1, ['riksdag'], ['ai-byrån']],
  )
  assert.deepEqual([t.distinct, t.distinctSig, t.distinctBh], [3, 2, 2])
})

test('the published file gives as many distinct tests as its diagnostics hold lags', () => {
  const d = JSON.parse(
    readFileSync('frontend/public/data/ai-act/diffusion.json', 'utf-8'),
  ) as Diffusion
  const t = lagTest(d)
  assert.equal(
    t.sig,
    d.diagnostics.primary.p_at_most_0_05 + d.diagnostics.amended.p_at_most_0_05,
  )
  assert.ok(
    t.distinct < t.tested &&
      t.distinctSig <= t.sig &&
      t.distinctBh <= t.distinctSig,
  )
})

test('amended and inserted articles are sorted by number, letters after the number', () => {
  const c = (article_number: string, change_type: string) => ({
    change_kind: 'provision',
    change_type,
    article_number,
    provision_title: null,
  })
  const out = amendedArticles([
    c('10', 'amended'),
    c('4a', 'inserted'),
    c('2', 'amended'),
    c('4', 'inserted'),
    {
      change_kind: 'recital',
      change_type: 'amended',
      article_number: '1',
      provision_title: null,
    },
  ])
  assert.deepEqual(
    out.amended.map((a) => a.n),
    ['2', '10'],
  )
  assert.deepEqual(
    out.inserted.map((a) => a.n),
    ['4', '4a'],
  )
})
