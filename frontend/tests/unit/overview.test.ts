import assert from 'node:assert/strict'
import test from 'node:test'
import type {
  Award,
  Employers,
  Feature,
  Organisations,
  Row,
} from '../../src/jobs/model.ts'
import { SNI_SECTIONS } from '../../src/jobs/grouping.ts'
import { DEFAULT_QUERY, search, sourceOf } from '../../src/jobs/query.ts'
import { NO_ROLE, rolesOf } from '../../src/jobs/roles.ts'
import {
  awardCount,
  bricksOf,
  contractExamples,
  EXAMPLE_PROFILE,
  matchExample,
  perBrick,
  sourceSplit,
  topEmployers,
  valley,
} from '../../src/jobs/overviewData.ts'

const row = (id: string, more: Partial<Row> = {}, org = ''): Row =>
  ({
    ad: {
      id,
      headline: id,
      employer: 'A',
      municipality: 'Stockholm',
      region: 'Stockholms län',
      organisation_number: org || null,
    },
    ...more,
  }) as Row
const from = (...kinds: string[]) => ({
  sources: kinds.map((source) => ({ source })) as Row['sources'],
})
const award = (publication_number: string, published: string, skill: string) =>
  ({
    publication_number,
    published,
    title: publication_number,
    skills: [{ skill, matched: skill }],
  }) as Award
const feature = (name: string, kind: string, share: number) =>
  ({ name, kind, share }) as Feature

test('a merged job counts once, in the source it was found in', () => {
  const split = sourceSplit([
    row('1', from('platsbanken')),
    row('2', from('platsbanken', 'ats')),
    row('3', from('ats', 'job_links')),
    row('4', from('jsearch')),
  ])
  assert.deepEqual(split, {
    ads: 6,
    boardAds: 2,
    board: 1,
    both: 1,
    outside: 2,
  })
})

test('the wall never has more bricks than its cap, and no part disappears', () => {
  assert.equal(perBrick(5636, 1200), 5)
  assert.equal(perBrick(40, 1200), 1)
  const parts = bricksOf(
    {
      key: 'x',
      label: 'x',
      count: 102,
      parts: [
        ['junior', 1],
        ['senior', 101],
        ['mid', 0],
      ],
    },
    10,
  )
  assert.deepEqual(parts, [
    ['junior', 1],
    ['senior', 10],
    ['mid', 0],
  ])
  assert.deepEqual(valley([5, 4, 3, 2, 1]), [5, 3, 1, 2, 4])
})

test('an award notice with several winners counts once', () => {
  const shared = award('1-2025', '2025-02-01', 'SQL')
  const orgs = {
    organisations: {
      a: { awards: [shared, award('2-2024', '2024-05-01', 'SQL')] },
      b: { awards: [shared] },
      c: {},
    },
  } as unknown as Organisations
  assert.deepEqual(awardCount(orgs), { notices: 2, since: '2024' })
  assert.deepEqual(awardCount(null), { notices: 0, since: '' })
})

test('a contract is related to a job only by its supplier and a concrete technology', () => {
  const orgs = {
    organisations: {
      a: {
        name: 'A',
        awards: [
          award('old', '2025-01-01', 'Java'),
          award('new', '2026-01-01', 'Java'),
          award('agile', '2026-05-01', 'agile'),
        ],
      },
      b: { name: 'B', awards: [award('other', '2026-06-01', 'Rust')] },
      c: { name: 'C', awards: [award('one', '2026-07-01', 'Java')] },
    },
  } as unknown as Organisations
  const jobs = [
    row('1', { features: ['Java', 'agile'] }, 'a'),
    row('2', { features: ['Java'] }, 'a'),
    row('3', { features: ['Java'] }, 'b'),
    row('4', { features: ['Java'] }, 'c'),
    row('5', { features: ['Java'] }),
  ]
  const found = contractExamples(jobs, orgs, [
    feature('Java', 'language', 0.1),
    feature('Rust', 'language', 0.01),
    feature('agile', 'practice', 0.2),
  ])
  // A supplier with several related jobs first, its newest related contract, and never B.
  assert.deepEqual(
    found.map((c) => [c.org, c.award.publication_number, c.jobs.length]),
    [
      ['a', 'new', 2],
      ['c', 'one', 1],
    ],
  )
  assert.deepEqual(contractExamples(jobs, null, []), [])
})

test('one employer per industry, without staffing', () => {
  const known = (code: string, intermediary = false) => ({
    name: code,
    section: { code, text: code },
    intermediary,
  })
  const employers = {
    employers: {
      a: known('K'),
      b: known('K'),
      c: known('O'),
      d: known('C'),
      e: known('P', true),
    },
  } as unknown as Employers
  const jobs = ['a', 'a', 'b', 'c', 'c', 'c', 'd', 'e'].map((org, i) =>
    row(String(i), {}, org),
  )
  assert.deepEqual(
    topEmployers(jobs, employers).map((e) => [e.org, e.jobs.length]),
    [
      ['a', 2],
      ['d', 1],
    ],
  )
})

test('the CV example shows both what is met and what is missing', () => {
  const facts = { role: 'data_engineering' }
  const jobs = [
    row('all', { facts, required: ['Python', 'SQL', 'Git'] }),
    row('some', { facts, required: ['Python', 'SQL', 'Kafka'] }),
    row('other', {
      facts: { role: 'frontend' },
      required: ['Python', 'SQL', 'Git', 'CSS'],
    }),
  ]
  const example = matchExample(jobs, EXAMPLE_PROFILE)
  assert.equal(example?.row.ad.id, 'some')
  assert.deepEqual(example?.result.missingRequired, ['Kafka'])
  assert.equal(matchExample([jobs[0]], EXAMPLE_PROFILE), null)
})

test('industry names follow SNI 2025, the version the register is read in', () => {
  assert.equal(SNI_SECTIONS.K[0], 'IT & telecommunications')
  assert.equal(SNI_SECTIONS.L[0], 'Finance & insurance')
  assert.equal(SNI_SECTIONS.O[0], 'Administrative & staffing')
  assert.equal(SNI_SECTIONS.P[0], 'Public administration & defence')
})

test('source filter and unclassified role filter match Overview counts exactly', () => {
  const rows = [
    row('1', from('platsbanken')),
    row('2', from('platsbanken', 'ats')),
    row('3', from('ats')),
    row('4', { ...from('jsearch'), facts: { role: 'data_engineering' } }),
  ]
  assert.equal(sourceOf(rows[0]), 'board')
  assert.equal(sourceOf(rows[1]), 'both')
  assert.equal(sourceOf(rows[2]), 'outside')
  assert.equal(search(rows, { ...DEFAULT_QUERY, source: 'outside' }).length, 2)
  assert.equal(search(rows, { ...DEFAULT_QUERY, source: 'board' }).length, 1)
  assert.equal(search(rows, { ...DEFAULT_QUERY, source: 'both' }).length, 1)
  assert.deepEqual(rolesOf(NO_ROLE), [NO_ROLE])
  assert.equal(search(rows, { ...DEFAULT_QUERY, role: NO_ROLE }).length, 3)
})
