/** Unit & parity tests for frontend BM25F search, query understanding and explainable match evidence (Sprint 3.14.6). */
import { test } from 'node:test'
import assert from 'node:assert/strict'
import {
  rows,
  type Ad,
  type Delivered,
  type Facts,
} from '../../src/jobs/model.ts'
import {
  matchExplanation,
  parseNaturalQuery,
  rankByBM25F,
  tokenizeQuery,
} from '../../src/jobs/bm25f.ts'
import {
  DEFAULT_QUERY,
  SEMANTIC_SEARCH_ENABLED,
  searchWithBM25F,
} from '../../src/jobs/query.ts'

const mkAd = (
  id: string,
  headline: string,
  municipality = 'Stockholm',
): Ad => ({
  id,
  headline,
  employer: 'Exempel AB',
  municipality,
  region: 'Stockholms län',
  occupation: null,
  employment_type: null,
  working_hours: null,
  published: `2026-12-2${id}T08:00:00`,
  changed: null,
  first_seen: '2026-12-28T08:00:00+00:00',
  application_deadline: null,
  removed_at: null,
  duplicate_of: null,
  source_url: `https://arbetsformedlingen.se/platsbanken/annonser/${id}`,
  application_url: null,
  expired: false,
})

test('tokenizeQuery preserves C#, C++, .NET and Node.js in parity with Python', () => {
  const toks = tokenizeQuery(
    'Utveckla backend i C#, .NET eller C++ och Node.js.',
  )
  assert.ok(toks.includes('c#'))
  assert.ok(toks.includes('.net'))
  assert.ok(toks.includes('c++'))
  assert.ok(toks.includes('node.js'))
})

test('BM25F ranks Swedish natural-language Data Engineer query and respects negative IT-support constraint', () => {
  const d = {
    ads: {
      ads: [
        mkAd('1', 'Data Engineer — Databricks & Python', 'Stockholm'),
        mkAd('2', 'Systemutvecklare Python & SQL', 'Stockholm'),
        mkAd('3', 'IT-support tekniker — Python & SQL verktyg', 'Stockholm'),
        mkAd('4', 'Frontend-utvecklare React', 'Göteborg'),
      ],
    },
    features: {
      features: [
        { name: 'Python' },
        { name: 'SQL' },
        { name: 'Databricks' },
        { name: 'React' },
      ],
      ads: { '1': [0, 1, 2], '2': [0, 1], '3': [0, 1], '4': [3] },
      facts: {
        '1': { role: 'data_engineering' },
        '2': { role: 'software' },
        '3': { role: 'it_support', junior: true },
        '4': { role: 'frontend' },
      } as Record<string, Facts>,
      intermediaries: [],
    },
  } as unknown as Delivered

  const list = rows(d, {})
  const q =
    'Jag är nyexaminerad inom AI och har praktiserat som Data Engineer. Jag vill arbeta med Python, SQL, Databricks och datapipelines i Stockholm. Jag är också öppen för systemutveckling men vill undvika IT-support.'
  const parsed = parseNaturalQuery(q)
  assert.equal(parsed.excludeSupport, true)
  assert.equal(parsed.isNaturalLanguage, true)

  const ranked = rankByBM25F(list, q)
  assert.equal(ranked[0].row.ad.id, '1')
  assert.ok(!ranked.some((x) => x.row.ad.id === '3'))

  const exp = matchExplanation(q, ranked[0].row)
  assert.deepEqual(exp.matchingSkills.sort(), ['Databricks', 'Python', 'SQL'])

  // Explicit role filter is NEVER bypassed by searchWithBM25F
  const restricted = searchWithBM25F(list, {
    ...DEFAULT_QUERY,
    list: 'all',
    role: 'data_engineer',
    q,
  })
  assert.deepEqual(
    restricted.map((r) => r.ad.id),
    ['1'],
  )
})

test('SEMANTIC_SEARCH_ENABLED is disabled by default', () => {
  assert.equal(SEMANTIC_SEARCH_ENABLED, false)
})
