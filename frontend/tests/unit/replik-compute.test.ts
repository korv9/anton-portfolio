/** Replik's figures: topic names and shares, eras, governments, AI mentions and the term filter. */
import test from 'node:test'
import assert from 'node:assert/strict'
import { readFileSync } from 'node:fs'
import {
  ARTIFACTS,
  aiByYear,
  byDecade,
  clean,
  decades,
  eraGrid,
  governments,
  partialYears,
  profile,
  topicId,
  topicName,
  yearly,
  type DebateTopics,
  type Eras,
  type Polar,
} from '../../src/replik/compute.ts'

const topics: DebateTopics = {
  clusters: [
    { id: 0, name: ['Migration and asylum', 'Migration och asyl'], size: 10 },
    { id: 1, name: [null, null], size: 5 },
    { id: 2, name: [null, null], size: 3 },
    { id: 3, name: ['Schools', null], size: 4 },
  ],
  diagnostics: { n: 22, noise_share: 0.1, seed_ari: { mean: 0.8 } },
  bge_m3: { topics: [] },
  shares: {
    rows: [
      ['debate-topics', '2001', 'all', 0, 0.4, 0.3, 0.5, 100],
      ['debate-topics', '1993', 'all', 0, 0.2, null, null, 40],
      ['debate-topics', '2000', 'all', 0, 0.3, 0.2, 0.4, 100],
      ['debate-topics-party', '2000', 'S', 0, 0.1, 0.05, 0.15, 50],
      ['debate-topics-party', '2000', 'S', 3, 0.2, 0.1, 0.3, 50],
      ['debate-topics-party', '2000', 'S', 1, 0.5, 0.4, 0.6, 50],
      ['debate-topics-party', '2000', 'M', 0, 0.3, 0.2, 0.4, 60],
      ['debate-topics-party', '2000', 'M', 3, 0.02, 0.01, 0.03, 60],
      ['debate-topics-party', '1990', 'S', 0, 0.2, 0.1, 0.3, 30],
    ],
  },
}

test('named topics keep their names; unnamed ones are described, never numbered', () => {
  assert.deepEqual(topicName(topics, 0), [
    'Migration and asylum',
    'Migration och asyl',
  ])
  assert.deepEqual(topicName(topics, 3), ['Schools', 'Schools'])
  assert.match(topicName(topics, 1)[0], /^Broad exchanges/)
  assert.match(topicName(topics, 2)[0], /^Other passages/)
  assert.equal(topicId(topics, 'Schools'), 3)
  assert.equal(topicId(topics, 'Nothing'), -1)
})

test('yearly and per-decade shares are sorted by period and keep an absent range absent', () => {
  const series = yearly(topics, 0)
  assert.deepEqual(
    series.map((s) => s.period),
    ['1993', '2000', '2001'],
  )
  assert.equal(series[0].low, null)
  assert.deepEqual(
    byDecade(topics, 'S', 0).map((s) => [s.period, s.value]),
    [
      ['1990', 0.2],
      ['2000', 0.1],
    ],
  )
  assert.deepEqual(decades(topics), ['1990', '2000'])
  assert.deepEqual([...partialYears(series)], ['1993'])
})

test('a party profile lists its largest topics and the named one it uses most above others', () => {
  const p = profile(topics, '2000', 'S')!
  assert.deepEqual(
    p.top.map((t) => t.id),
    [1, 3, 0],
  )
  assert.equal(p.distinctive?.id, 3) // unnamed topic 1 is never distinctive
  assert.equal(p.passages, 50)
  assert.equal(profile(topics, '2000', 'KD'), null)
})

test('the era grid averages each era over its sessions', () => {
  const eras: Eras = {
    clusters: [
      { sessions: ['1993/94', '1994/95'], top_topics: [[7, 'skatt', 0.5, 2]] },
      { sessions: ['2010/11'], top_topics: [[8, 'skola', 0.4, 2]] },
    ],
    breaks: [1],
    diagnostics: {
      bootstrap_ari: { mean: 0.9 },
      null: { p: 0.01 },
      ami_reference: { government: 0.3 },
    },
    topic_shares: {
      sessions: ['1993/94', '1994/95', '2010/11'],
      topics: [
        [7, 'skatt'],
        [8, 'skola'],
      ],
      rows: [
        [0.6, 0.1],
        [0.4, 0.3],
        [0.2, 0.7],
      ],
    },
  }
  const g = eraGrid(eras)
  assert.deepEqual(
    g.eras.map((e) => e.name),
    ['1993–95', '2010–11'],
  )
  assert.deepEqual(g.ids, [7, 8])
  assert.deepEqual(
    g.cells.map((r) => r.map((v) => Math.round(v * 100))),
    [
      [50, 20],
      [20, 70],
    ],
  )
})

test('governments join consecutive sessions with the same parties in any order', () => {
  const s = (session: string, auc: number, parties: string[]) => ({
    session,
    within_debate_auc: auc,
    governing_parties: parties,
    permutation_p: 0.001,
  })
  const polar: Polar = {
    sessions: [
      s('2005/06', 0.6, ['S']),
      s('2006/07', 0.7, ['M', 'C']),
      s('2007/08', 0.8, ['C', 'M']),
      s('2008/09', 0.5, ['S']),
    ],
  }
  const g = governments(polar)
  assert.deepEqual(
    g.map((b) => [b.parties, b.first, b.last]),
    [
      ['S', '2005/06', '2005/06'],
      ['C, M', '2006/07', '2007/08'],
      ['S', '2008/09', '2008/09'],
    ],
  )
  assert.ok(Math.abs(g[1].mean - 0.75) < 1e-12)
  assert.deepEqual([g[1].min, g[1].max], [0.7, 0.8])
})

test('AI mentions per year pool the chosen parties and give 0 for a year without speeches', () => {
  const rows = [
    { party: 'S', year: 2024, speeches: 100, ai_speeches: 5 },
    { party: 'M', year: 2024, speeches: 100, ai_speeches: 15 },
    { party: 'S', year: 2023, speeches: 0, ai_speeches: 0 },
  ]
  assert.deepEqual(aiByYear(rows), [
    { year: 2023, value: 0, n: 0 },
    { year: 2024, value: 10, n: 200 },
  ])
  assert.equal(aiByYear(rows, 'M')[0].value, 15)
})

test('field codes are filtered from the terms, by the list the Python export uses', () => {
  const python = readFileSync('platform/nlp/issue_lexicon.py', 'utf-8')
  const listed = python.match(/^ARTIFACTS = frozenset\(\{([^}]*)\}\)/m)
  assert.ok(listed, 'ARTIFACTS in platform/nlp/issue_lexicon.py')
  assert.deepEqual(
    [...listed[1].matchAll(/"([^"]+)"/g)].map((m) => m[1]).sort(),
    [...ARTIFACTS].sort(),
  )
  const term = (stem: string, word = stem) => ({
    stem,
    word,
    now: 1,
    before: 0,
  })
  assert.deepEqual(
    clean([term('skol'), term('mergeformatx'), term('x', 'hyperlinks')]).map(
      (t) => t.stem,
    ),
    ['skol'],
  )
})
