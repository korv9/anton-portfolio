/** New jobs: which day an ad belongs to, what is new, and what the previous visit had. */
import assert from 'node:assert/strict'
import { test } from 'node:test'
import { brickWall } from '../../src/jobs/grouping.ts'
import type { Row } from '../../src/jobs/model.ts'
import { openUniqueVacancies } from '../../src/jobs/newMatches.ts'
import {
  dated,
  newJobs,
  nextVisit,
  type Cutoff,
  type Since,
} from '../../src/jobs/newJobs.ts'

let n = 0
const row = (
  published: string | null,
  first_seen: string,
  extra: Partial<Row['ad']> = {},
): Row => {
  const id = extra.id ?? `a${++n}`
  return {
    ad: {
      id,
      headline: `Job ${id}`,
      employer: `Employer ${id}`,
      municipality: 'Solna',
      region: 'Stockholms län',
      occupation: null,
      source_url: `https://example.com/${id}`,
      published,
      first_seen,
      ...extra,
    } as Row['ad'],
    reviewId: id,
    features: [],
  } as unknown as Row
}
const NOW = new Date('2026-12-23T09:00:00Z') // 10:00 in Sweden
const feed = (
  rows: Row[],
  since: Since = '7',
  cutoff: Cutoff | null = null,
  now = NOW,
) => newJobs(rows, since, now, cutoff)
const ids = (rows: Row[], since: Since, cutoff: Cutoff | null = null) => {
  const f = feed(rows, since, cutoff)
  return [...f.days.flatMap((d) => d.rows), ...f.undated].map(
    (d) => d.row.ad.id,
  )
}

test('days run newest first, and times within a day do too', () => {
  const rows = [
    row('2026-12-21T08:00:00', '2026-12-21T09:00:00Z', { id: 'old' }),
    row('2026-12-23T07:00:00', '2026-12-23T07:00:00Z', { id: 'early' }),
    row('2026-12-23T09:30:00', '2026-12-23T09:00:00Z', { id: 'late' }),
    row('2026-12-23', '2026-12-23', { id: 'untimed' }),
  ]
  assert.deepEqual(ids(rows, '7'), ['late', 'early', 'untimed', 'old'])
  assert.deepEqual(
    feed(rows).days.map((d) => [d.day, d.rows.length]),
    [
      ['2026-12-23', 3],
      ['2026-12-21', 1],
    ],
  )
})

test('a day is the Swedish one, in winter and in summer time', () => {
  assert.equal(
    dated(row('2026-12-22T23:30:00Z', '2026-12-22T23:40:00Z'))?.day,
    '2026-12-23',
  )
  const summer = dated(row('2026-06-30T22:30:00Z', '2026-06-30T22:40:00Z'))
  assert.equal(summer?.day, '2026-07-01')
  assert.equal(summer?.time, '00:30')
  // The clock goes back on 25 October 2026; 7 days are still 7 dates.
  const rows = ['2026-10-26', '2026-10-25', '2026-10-20', '2026-10-19'].map(
    (d) => row(d, d, { id: d }),
  )
  const f = feed(rows, '7', null, new Date('2026-10-26T00:30:00Z'))
  assert.deepEqual(
    f.days.map((d) => d.day),
    ['2026-10-26', '2026-10-25', '2026-10-20'],
  )
})

test('a time is shown only when a source states one', () => {
  assert.equal(dated(row('2026-12-22', '2026-12-22'))?.time, '')
  assert.equal(
    dated(row('2026-12-22T00:00:07', '2026-12-22T01:00:00Z'))?.time,
    '',
  )
  assert.equal(
    dated(row('2026-12-22T20:29:00', '2026-12-22T20:00:00Z'))?.time,
    '20:29',
  )
})

test('an ad without a publication date is kept apart as found', () => {
  const f = feed([row(null, '2026-12-22')])
  assert.equal(f.days.length, 0)
  assert.equal(f.undated[0].kind, 'found')
  assert.equal(f.total, 1)
})

test('a backfilled ad keeps its old publication day', () => {
  const old = row('2026-08-01', '2026-12-22', { id: 'backfill' })
  assert.deepEqual(ids([old], '30'), [])
  assert.deepEqual(ids([old], 'visit', { at: '2026-12-21T00:30:00Z' }), [])
})

test('an ad published again is not new, nor is one dated ahead', () => {
  const again = dated(row('2026-12-22T08:00:00', '2026-10-01T04:00:00Z'))
  assert.deepEqual([again?.kind, again?.day], ['republished', '2026-10-01'])
  assert.deepEqual(ids([row('2026-12-30', '2026-12-30')], '7'), [])
})

test('24 hours counts hours where a time is known', () => {
  const rows = [
    row('2026-12-22T10:30:00', '2026-12-22T10:00:00Z', { id: 'in' }),
    row('2026-12-22T09:30:00', '2026-12-22T09:00:00Z', { id: 'out' }),
    row('2026-12-22', '2026-12-22', { id: 'day' }),
    row('2026-12-21', '2026-12-21', { id: 'before' }),
  ]
  assert.deepEqual(ids(rows, '1'), ['in', 'day'])
})

test('the same job from two sources is one new job, at its earliest day', () => {
  const twice = [
    row('2026-12-22T08:00:00', '2026-12-22T09:00:00Z', {
      id: 'pb',
      headline: 'Data Engineer',
      employer: 'Exempel AB',
    }),
    row('2026-12-21', '2026-12-21', {
      id: 'ats-1',
      headline: 'Data Engineer',
      employer: 'Exempel AB',
    }),
  ]
  const f = feed(openUniqueVacancies(twice))
  assert.equal(f.total, 1)
  assert.equal(f.days[0].day, '2026-12-21')
})

test('since the last visit follows when an ad was found', () => {
  const cutoff = { at: '2026-12-22T00:30:00Z' }
  const rows = [
    row('2026-12-21T15:00:00', '2026-12-22T06:00:00Z', { id: 'after' }),
    row('2026-12-21T15:00:00', '2026-12-21T16:00:00Z', { id: 'before' }),
    row('2026-12-22', '2026-12-22', { id: 'same-day' }),
  ]
  assert.deepEqual(ids(rows, 'visit', cutoff), ['same-day', 'after'])
  assert.deepEqual(ids(rows, 'visit', { ...cutoff, reviewed: true }), ['after'])
  assert.deepEqual(ids(rows, 'visit'), [])
})

test('a visit keeps its cutoff until the reader has been away', () => {
  const at = (h: number) => Date.parse('2026-12-23T00:00:00Z') + h * 3_600_000
  const A = '2026-12-21T00:30:00Z'
  const B = '2026-12-22T00:30:00Z'
  const first = nextVisit(null, A, at(0) - 48 * 3_600_000)
  assert.equal(first.cutoff, null)
  const second = nextVisit(JSON.stringify(first), B, at(9))
  assert.equal(second.cutoff?.at, A)
  // A reload soon after changes nothing, whatever data it has.
  const reload = nextVisit(JSON.stringify(second), B, at(10))
  assert.equal(reload.cutoff?.at, A)
  assert.equal(nextVisit(JSON.stringify(reload), B, at(20)).cutoff?.at, B)
})

test('what was marked as seen stays seen until newer data has been read', () => {
  const B = '2026-12-22T00:30:00Z'
  const seen = {
    cutoff: { at: B, reviewed: true },
    latest: B,
    active: Date.parse('2026-12-22T09:00:00Z'),
  }
  assert.deepEqual(
    nextVisit(JSON.stringify(seen), '2026-12-23T00:30:00Z', NOW.getTime())
      .cutoff,
    { at: B, reviewed: true },
  )
})

test('a damaged or future visit counts as none', () => {
  const now = NOW.getTime()
  for (const raw of [
    '{not json',
    '7',
    '{}',
    '{"latest":"never","active":1}',
    '{"latest":"2031-01-01T00:00:00Z","active":1,"cutoff":{"at":"2031-01-01"}}',
  ])
    assert.equal(nextVisit(raw, '2026-12-23T00:30:00Z', now).cutoff, null, raw)
})

test('a brick wall is exact when small, shares when large, always the same', () => {
  const bricks = (p: string) => p.split('M').length - 1
  const small = brickWall(
    { junior: 3, mid: 2, senior: 1, student: 0, none: 0 },
    18,
    3,
  )
  assert.equal(small.exact, true)
  assert.deepEqual(
    [small.paths.junior, small.paths.mid, small.paths.senior].map(bricks),
    [3, 2, 1],
  )
  assert.equal(small.lines, 1)
  const tones = { junior: 1, mid: 400, senior: 800, student: 0, none: 100 }
  const large = brickWall(tones, 18, 3)
  assert.equal(large.exact, false)
  assert.equal(large.lines, 3)
  assert.ok(bricks(large.paths.junior) >= 1)
  assert.deepEqual(large, brickWall({ ...tones }, 18, 3))
  // Both edges are straight: no brick leaves the wall and every row reaches its end.
  const right = new Map<number, number>()
  for (const p of Object.values(large.paths))
    for (const [, x, y, w] of p.matchAll(/M(\d+) (\d+)h(\d+)/g))
      right.set(+y, Math.max(right.get(+y) ?? 0, +x + +w))
  assert.deepEqual([...right.values()], [large.width, large.width, large.width])
})
