/** The job assistant's desk: rows and marks, list tabs, filters, sorting and the ad lead. */
import { test } from 'node:test'
import assert from 'node:assert/strict'
import {
  buildEmployerTimelines,
  evaluateContractSignals,
  intervalLabel,
  linksForVacancy,
} from '../../src/jobs/contractLinks.ts'
import type {
  Award,
  Organisation,
  Organisations,
} from '../../src/jobs/model.ts'
import {
  https,
  recordsNote,
  rows,
  type Ad,
  type AdFeatures,
  type Delivered,
  type Facts,
  type Feature,
  type Row,
} from '../../src/jobs/model.ts'
import {
  DEFAULT_QUERY,
  daysBetween,
  facetCounts,
  freshnessAt,
  isFiltered,
  isStale,
  listCounts,
  parseQuery,
  parseTimestamp,
  queryParams,
  search,
  splitLead,
  syncAge,
} from '../../src/jobs/query.ts'
import { stackFit } from '../../src/jobs/stack.ts'
import { createSyncQueue, merge, type SyncStore } from '../../src/jobs/mine.ts'
import { inProfile, placeOf } from '../../src/jobs/scope.ts'
import { CORE, coreShares } from '../../src/jobs/shares.ts'
import { similar } from '../../src/jobs/similar.ts'
import { deadlines } from '../../src/jobs/ics.ts'
import { normalizePreferences } from '../../src/jobs/preferences.ts'
import { parseHash } from '../../src/router.ts'
import { parseAdSections } from '../../src/jobs/adSections.ts'
import { evaluateTechnicalFit } from '../../src/jobs/techMatch.ts'
import {
  MISSING_GROUP,
  buildGroups,
  filterByGroups,
  listGroupOptions,
  resolveSubgroupDim,
} from '../../src/jobs/grouping.ts'
import {
  inPublishedWindow,
  isStackMatch,
  matchReason,
  openUniqueVacancies,
  stockholmDay,
} from '../../src/jobs/newMatches.ts'
import type { Employers } from '../../src/jobs/model.ts'

const ad = (id: string, extra: Partial<Ad> = {}): Ad => ({
  id,
  headline: `Data Engineer ${id}`,
  employer: 'Exempel AB',
  municipality: 'Stockholm',
  region: 'Stockholms län',
  occupation: null,
  employment_type: null,
  working_hours: null,
  published: `2026-10-2${id}T08:00:00`,
  changed: null,
  first_seen: '2026-10-23T10:00:00+00:00',
  application_deadline: null,
  removed_at: null,
  duplicate_of: null,
  source_url: `https://arbetsformedlingen.se/platsbanken/annonser/${id}`,
  application_url: null,
  expired: false,
  ...extra,
})
const delivered = (ads: Ad[], facts: Record<string, Facts>) =>
  ({
    ads: { ads },
    features: {
      features: [{ name: 'Databricks' }, { name: 'SQL' }],
      ads: { '2': [0, 1], '4': [0] },
      facts,
      intermediaries: ['5560000004'],
    },
  }) as unknown as Delivered

test('the route has its own page and legacy #jobs addresses redirect cleanly', () => {
  assert.equal(parseHash('#jobbricks').page, 'jobbricks')
  assert.equal(parseHash('#jobbricks?ad=1&list=saved').page, 'jobbricks')
  assert.equal(parseHash('#jobs').page, 'jobbricks')
  assert.equal(parseHash('#jobs').path, '#jobbricks')
  assert.equal(parseHash('#jobs?ad=1&list=saved').page, 'jobbricks')
  assert.notEqual(parseHash('#jobb-it').page, 'jobbricks')
})

const DAY = '2026-10-23'
const board = (mine = {}) => {
  const d = delivered(
    [
      ad('1', { application_deadline: '2026-11-30T23:59:59' }),
      ad('2', {
        application_deadline: '2026-10-30T23:59:59',
        municipality: 'Solna',
      }),
      ad('3'),
      ad('4', { organisation_number: '5560000004' }),
      ad('5', { removed_at: '2026-10-22T10:00:00' }),
      ad('6', { duplicate_of: '1' }),
      ad('7', { expired: true }),
    ],
    {
      '1': { role: 'bi' },
      '2': {
        role: 'data_engineering',
        remote: true,
        junior: true,
        graduate: true,
      },
      '3': { role: 'data_engineering', junior: true, years: 3 },
    },
  )
  return rows(d, mine)
}
const ids = (xs: { ad: Ad }[]) => xs.map((r) => r.ad.id)
const q = (extra: Partial<typeof DEFAULT_QUERY>) => ({
  ...DEFAULT_QUERY,
  ...extra,
})

test('the board lists open ads with their facts, and any ad the reader marked', () => {
  assert.deepEqual(ids(board()).sort(), ['1', '2', '3', '4'])
  const marked = board({ '5': 'applied', '7': 'saved' })
  assert.deepEqual(ids(marked).sort(), ['1', '2', '3', '4', '5', '7'])
  assert.equal(marked.find((r) => r.ad.id === '4')?.facts, undefined)
  assert.equal(marked.find((r) => r.ad.id === '1')?.facts?.role, 'bi')
})

test('every ad is the default list, by nearest deadline; a stack weighs the sort', () => {
  const all = board()
  assert.deepEqual(ids(search(all, DEFAULT_QUERY)), ['2', '1', '3', '4'])
  // All: the nearest deadline first, ads without one last.
  assert.deepEqual(ids(search(all, q({ list: 'all' }))), ['2', '1', '3', '4'])
  // A technology from features.json keeps the ads that name it, matched or not.
  assert.deepEqual(ids(search(all, q({ list: 'all', skill: 'Databricks' }))), [
    '2',
    '4',
  ])
  // Several technologies keep the ads that name them all; each counts what adding it leaves.
  const both = q({ list: 'all', skill: 'Databricks,SQL' })
  assert.deepEqual(ids(search(all, both)), ['2'])
  assert.deepEqual(
    [...facetCounts(all, q({ list: 'all', skill: 'SQL' })).skill],
    [
      ['Databricks', 1],
      ['SQL', 1],
    ],
  )
  // An organisation number keeps that legal entity's ads, whatever name they are written with.
  assert.deepEqual(ids(search(all, q({ list: 'all', org: '5560000004' }))), [
    '4',
  ])
  // A link with the organisation number keeps it; a malformed number is dropped, and a name in q
  // still searches the text as before.
  const params = (s: string) => new URLSearchParams(s)
  assert.equal(parseQuery(params('org=5560000004')).org, '5560000004')
  assert.equal(parseQuery(params('org=19800101')).org, '')
  assert.equal(parseQuery(params('q=Exempel')).q, 'Exempel')
  // A stack weighs the sort: the ads it covers best first, then the nearest deadline; it never
  // filters (the required technologies under Filters do).
  assert.deepEqual(ids(search(all, q({ stack: 'Databricks,SQL' }))), [
    '2',
    '4',
    '1',
    '3',
  ])
  // An ad of a consultancy or staffing firm is told apart from the others.
  assert.deepEqual(ids(search(all, q({ list: 'all', hire: 'intermediary' }))), [
    '4',
  ])
})

test('the saved, applied and closed tabs hold the marks, and the counts follow the search', () => {
  const all = board({ '1': 'saved', '3': 'applied', '4': 'closed' })
  assert.deepEqual(ids(search(all, q({ list: 'saved' }))), ['1'])
  assert.deepEqual(ids(search(all, q({ list: 'applied' }))), ['3'])
  assert.deepEqual(listCounts(all, DEFAULT_QUERY), {
    saved: 1,
    applied: 1,
    closed: 1,
    all: 4,
  })
  assert.equal(listCounts(all, q({ q: 'sql' })).all, 1)
})

test('free text searches the title, the employer and the named technologies', () => {
  const all = board()
  assert.deepEqual(ids(search(all, q({ q: 'SQL', list: 'all' }))), ['2'])
  assert.deepEqual(
    ids(search(all, q({ q: 'exempel engineer 3', list: 'all' }))),
    ['3'],
  )
})

test('new graduates are a filter of their own, whatever the level', () => {
  const d = delivered([ad('1'), ad('2'), ad('3'), ad('4')], {
    '1': { experience_level: 'mid', graduate: true },
    '2': { experience_level: 'mid' },
    '3': { graduate: true },
    '4': { experience_level: 'junior' },
  })
  const all = rows(d, {})
  const found = (extra: Partial<typeof DEFAULT_QUERY>) =>
    ids(search(all, q({ list: 'all', ...extra }))).sort()
  assert.deepEqual(found({ graduate: '1' }), ['1', '3'])
  assert.deepEqual(found({ graduate: '1', level: 'mid' }), ['1'])
  assert.equal(facetCounts(all, q({ list: 'all' })).graduate.get('1'), 2)
  // The filter was a level before 3.12.1.
  const old = parseQuery(new URLSearchParams('level=graduate'))
  assert.deepEqual([old.level, old.graduate], ['', '1'])
  const prefs = normalizePreferences({ level: 'graduate' })
  assert.deepEqual([prefs.level, prefs.graduate], ['', '1'])
})

test('place, role and seniority narrow the list and count their options', () => {
  const all = board()
  const inAll = (extra: Partial<typeof DEFAULT_QUERY>) =>
    ids(search(all, q({ list: 'all', ...extra })))
  assert.deepEqual(inAll({ place: 'Solna' }), ['2'])
  assert.deepEqual(inAll({ work: 'remote' }), ['2'])
  assert.deepEqual(inAll({ role: 'bi_developer' }), ['1'])
  assert.deepEqual(inAll({ level: 'junior' }), ['2', '3'])
  assert.deepEqual(inAll({ graduate: '1' }), ['2'])
  assert.deepEqual(inAll({ level: 'not_senior' }), [])
  const c = facetCounts(all, q({ list: 'all', place: 'Stockholm' }))
  assert.equal(c.place.get('Stockholm'), 3)
  assert.equal(c.place.get('Solna'), 1)
  assert.equal(c.role.get('bi_developer'), 1, 'the place filter is kept')
})

test('the query round-trips through the address and drops defaults and junk', () => {
  const base = new URLSearchParams('ad=7&lang=sv')
  const query = q({ q: 'dbt', place: 'Solna', list: 'saved' })
  const params = queryParams(base, query)
  assert.equal(params.toString(), 'ad=7&lang=sv&q=dbt&list=saved&place=Solna')
  assert.deepEqual(parseQuery(params), query)
  assert.deepEqual(
    parseQuery(new URLSearchParams('list=everything&level=2&sort=x')),
    DEFAULT_QUERY,
  )
  assert.deepEqual(
    parseQuery(new URLSearchParams('place=Atlantis&role=bi'), board()),
    q({ role: 'bi_developer' }),
    'a place or role no loaded ad has falls back to the default',
  )
  // Without a profile the default tab is all, and the address leaves it out.
  assert.equal(parseQuery(new URLSearchParams(), [], 'all').list, 'all')
  assert.equal(
    queryParams(new URLSearchParams(), q({ list: 'all' }), 'all').toString(),
    '',
  )
  assert.equal(queryParams(new URLSearchParams(), DEFAULT_QUERY).toString(), '')
  assert.equal(isFiltered(q({ list: 'saved' })), false)
  assert.equal(isFiltered(q({ level: 'junior' })), true)
})

test('the owner store wins over the device, pending local edits are preserved, and older statuses read as a mark', () => {
  const merged = merge(
    { a: 'saved', b: 'applied', c: 'closed' },
    {
      a: { status: 'interview', note: '' },
      b: { status: 'new', note: '' },
      d: { status: 'interesting', note: '' },
      e: { status: 'rejected', note: '' },
    },
    {
      b: 'saved',
      d: null,
    },
  )
  assert.deepEqual(merged, {
    a: 'applied',
    b: 'saved',
    c: 'closed',
    e: 'closed',
  })
})

test('sync queue serializes writes per ad ID and retains failed writes until retried', async () => {
  const map: Record<string, 'saved' | 'applied' | 'closed' | null> = {}
  const store: SyncStore = {
    read: () => ({ ...map }),
    set: (id, m) => {
      map[id] = m ?? null
    },
    clear: (id) => {
      delete map[id]
    },
  }
  const sent: { id: string; mark: string | undefined }[] = []
  const unsyncedLog: boolean[] = []
  let activeFor1 = 0
  let maxConcurrentFor1 = 0
  let releaseFirst!: () => void
  let fail1 = false

  const queue = createSyncQueue(
    async (id, mark) => {
      sent.push({ id, mark })
      if (id === '1') {
        activeFor1++
        maxConcurrentFor1 = Math.max(maxConcurrentFor1, activeFor1)
        try {
          if (sent.length === 1) {
            await new Promise<void>((r) => {
              releaseFirst = r
            })
          }
          if (fail1) throw new Error('offline')
        } finally {
          activeFor1--
        }
      }
    },
    ({ unsynced }) => unsyncedLog.push(unsynced),
    store,
  )

  const first = queue.enqueue('1', 'saved')
  const second = queue.enqueue('1', 'applied')
  const third = queue.enqueue('1', 'closed')
  releaseFirst()
  await Promise.all([first, second, third])

  assert.equal(maxConcurrentFor1, 1, 'writes per ad ID never overlap')
  assert.deepEqual(sent, [
    { id: '1', mark: 'saved' },
    { id: '1', mark: 'closed' },
  ])
  assert.deepEqual(map, {})
  assert.equal(unsyncedLog.at(-1), false)

  // If ad 1 fails, a subsequent success on ad 2 does not clear unsynced until ad 1 flushes.
  fail1 = true
  await queue.enqueue('1', 'applied')
  assert.equal(unsyncedLog.at(-1), true)
  assert.equal(map['1'], 'applied')

  await queue.enqueue('2', 'saved')
  assert.equal(unsyncedLog.at(-1), true)
  assert.equal(map['1'], 'applied')
  assert.equal(map['2'], undefined)

  fail1 = false
  await queue.flushAll()
  assert.equal(unsyncedLog.at(-1), false)
  assert.deepEqual(map, {})
})

test('the lead is the first lines, never past a blank line', () => {
  assert.deepEqual(splitLead('Kort intro.\n\nResten av annonsen.'), [
    'Kort intro.',
    'Resten av annonsen.',
  ])
  const long = Array.from({ length: 10 }, (_, i) => `Rad ${i} `.repeat(10))
  const [lead, rest] = splitLead(long.join('\n'))
  assert.ok(lead.length >= 250 && lead.length < 400, String(lead.length))
  assert.ok(rest.startsWith('Rad 5'))
  assert.deepEqual(splitLead('Bara en rad.'), ['Bara en rad.', ''])
})

test('days are whole calendar days and the sync age is in hours', () => {
  assert.equal(daysBetween('2026-10-21T23:59:00', DAY), 2)
  assert.equal(daysBetween(DAY, '2026-10-23T23:59:59'), 0)
  assert.equal(daysBetween(null, DAY), null)
  const now = new Date('2026-10-23T12:00:00Z')
  assert.equal(syncAge('2026-10-23T08:30:00+00:00', now), 3.5)
  assert.equal(syncAge(undefined, now), null)
})

test('the owner note tells a refused token, missing storage and an unreachable Worker apart', () => {
  assert.match(recordsNote('token')[0], /token was not accepted/)
  assert.match(recordsNote('storage')[0], /store is not set up/)
  assert.match(recordsNote('offline')[0], /could not be reached/)
  for (const p of ['token', 'storage', 'offline'] as const) {
    const [en, sv] = recordsNote(p)
    // Calm copy: no HTTP codes, and both languages present.
    assert.doesNotMatch(en, /\d{3}/)
    assert.ok(sv.length > 0 && sv !== en)
  }
})

test('only absolute https links from the source data are linked', () => {
  const ok = 'https://arbetsformedlingen.se/platsbanken/annonser/1'
  assert.equal(https(ok), ok)
  for (const bad of [
    'javascript:alert(1)',
    'JAVASCRIPT:alert(1)',
    'data:text/html,x',
    'http://example.se/ad',
    '//example.se/ad',
    '/platsbanken/1',
    'not a url',
    '',
    null,
    undefined,
  ])
    assert.equal(https(bad), undefined, String(bad))
})

test('similar ads share technologies, and saved deadlines become calendar events', () => {
  const all = board()
  const two = all.find((r) => r.ad.id === '2')!
  // Ad 4 names Databricks only: one shared of two, at the 0.5 Jaccard it needs at least 0.4.
  assert.deepEqual(
    similar(two, all).map((r) => r.ad.id),
    ['4'],
  )
  const ics = deadlines(
    all,
    'https://example.org/',
    new Date('2026-12-01T10:00:00Z'),
  )
  assert.ok(ics.startsWith('BEGIN:VCALENDAR\r\n'))
  assert.equal(ics.match(/BEGIN:VEVENT/g)?.length, 2)
  assert.match(ics, /DTSTART;VALUE=DATE:20261130/)
  assert.match(ics, /UID:job-1@example\.org/)
})

test('saved ads and old links survive the organisation and vocabulary changes', () => {
  // An ad only other boards carry keeps the id links-<link_id>, so its saved mark still finds it,
  // and now carries the organisation number its employer ties to.
  const d = {
    ...delivered([ad('1')], {}),
    links: {
      ads: [
        {
          link_id: 'abc',
          review_aliases: ['links-ats-old', 'links-jsearch-old'],
          headline: 'Data Engineer',
          employer: 'Exempel AB',
          municipality: null,
          region: null,
          employment_type: null,
          published: null,
          first_seen: '2026-10-23',
          application_deadline: null,
          links: [{ site: 'thehub.io', url: 'https://thehub.io/jobs/1' }],
          organisation_number: '5560000004',
        },
      ],
    },
  } as unknown as Delivered
  const link = rows(d, { 'links-abc': 'saved' }).find(
    (r) => r.ad.id === 'links-abc',
  )
  assert.equal(link?.mine, 'saved')
  assert.equal(link?.ad.organisation_number, '5560000004')
  assert.equal(link?.intermediary, true)
  assert.equal(link?.reviewId, 'links-abc')
  const previous = rows(d, { 'links-ats-old': 'applied' }).find((r) =>
    r.merged_ids?.includes('links-ats-old'),
  )
  assert.equal(previous?.ad.id, 'links-abc')
  assert.equal(previous?.reviewId, 'links-ats-old')
  assert.equal(previous?.mine, 'applied')
  const conflict = rows(d, {
    'links-ats-old': 'applied',
    'links-jsearch-old': 'saved',
  }).find((r) => r.ad.id === 'links-abc')
  assert.equal(conflict?.mine, undefined)
  assert.equal(conflict?.reviewId, 'links-abc')
  // A renamed technology keeps its old link; a name in q still searches the text.
  const p = (s: string) => new URLSearchParams(s)
  assert.equal(parseQuery(p('skill=Fabric')).skill, 'Microsoft Fabric')
  assert.equal(parseQuery(p('skill=Fabric,SQL')).skill, 'Microsoft Fabric,SQL')
  assert.equal(parseQuery(p('q=Exempel AB')).q, 'Exempel AB')
})

test('role and place are the entry: All of Sweden by default, county or municipality by choice', () => {
  const all = board()
  const p = (s: string) => parseQuery(new URLSearchParams(s), all)
  // No place chosen is All of Sweden (sverige); the address leaves the default out.
  assert.equal(placeOf(p('').place), 'sverige')
  assert.equal(queryParams(new URLSearchParams(), p('')).toString(), '')
  // An explicit whole country stays in the address, so a reload keeps it.
  assert.equal(
    queryParams(new URLSearchParams(), p('place=sverige')).toString(),
    'place=sverige',
  )
  assert.deepEqual(ids(search(all, p('place=sverige'))), ['2', '1', '3', '4'])
  // A county and a municipality, as the ads write them.
  assert.deepEqual(ids(search(all, p('place=Solna'))), ['2'])
  assert.equal(p('place=Stockholms län').place, 'Stockholms län')
  // Old links: a role category is its profile, list=good opens every ad, place=remote is the
  // work form, a renamed technology keeps its link.
  assert.equal(p('role=data_engineering').role, 'data_engineer')
  assert.equal(p('role=applied_ai').role, 'ml_engineer')
  assert.equal(p('list=good').list, 'all')
  assert.deepEqual(
    [p('place=remote').place, p('place=remote').work],
    ['', 'remote'],
  )
  assert.equal(inProfile('software', 'systems_developer'), true)
  assert.equal(inProfile('bi', 'data_analyst'), false)
})

test('core technologies: real shares of current Platsbanken ads, at most eight, no ways of working', () => {
  const feature = (name: string, kind: string) => ({ name, kind }) as Feature
  const catalogue = [
    feature('Python', 'language'),
    feature('SQL', 'database'),
    feature('Databricks', 'platform'),
    feature('Microsoft Fabric', 'platform'),
    feature('agile', 'practice'),
    ...'ABCDEFGH'.split('').map((c) => feature(`Tool ${c}`, 'platform')),
  ]
  const row = (id: string, features: string[], extra: Partial<Ad> = {}) =>
    ({ ad: ad(id, extra), features }) as Row
  const rowsList = [
    row('1', ['Python', 'SQL', 'agile', 'Tool A', 'Tool B', 'Tool C']),
    row('2', ['Python', 'Tool D', 'Tool E', 'Tool F', 'Tool G', 'Tool H']),
    { ad: ad('5'), features: [] } as Row, // current Platsbanken ad with 0 matched skills
    { ad: ad('6') } as Row, // current Platsbanken ad omitted from features.ads because 0 matched
    row('3', ['Python'], { removed_at: '2026-10-01T00:00:00' }), // not current
    row('4', ['Python'], { duplicate_of: '1' }), // a copy
    { ad: ad('links-9'), features: ['Python'], external: [] } as unknown as Row, // other boards only
  ]
  const got = coreShares(rowsList, catalogue, 'data_engineer')
  assert.equal(got.total, 4)
  assert.equal(got.shares.length, CORE)
  assert.deepEqual(got.shares[0], {
    name: 'Python',
    kind: 'language',
    ads: 2,
    share: 0.5,
  })
  assert.equal(
    got.shares.some((s) => s.name === 'agile'),
    false,
  )
  // Databricks and Fabric are always there for a Data Engineer, even at 0 %.
  assert.deepEqual(
    got.shares
      .filter((s) => s.name.match(/Databricks|Fabric/))
      .map((s) => s.ads),
    [0, 0],
  )
  assert.deepEqual(coreShares([], catalogue, ''), { total: 0, shares: [] })
  assert.deepEqual(coreShares(rowsList, [], 'data_engineer'), {
    total: 0,
    shares: [],
  })
})

test('freshness uses status.fetched_until over ads.generated_at and interprets naive Stockholm timestamps', () => {
  const now = new Date('2026-11-02T23:30:00Z')
  const staleData = {
    ads: {
      generated_at: '2026-11-02T23:25:00+00:00',
      counts: { current: 1, removed: 0, duplicates: 0 },
      ads: [],
    },
    status: {
      // 14:03 Stockholm CET == 13:03 UTC -> 10.45h old -> stale (> 8h), even though ads.generated_at is 5m old.
      fetched_until: '2026-11-02T14:03:00',
      runs: [],
    },
  }
  assert.equal(freshnessAt(staleData), '2026-11-02T14:03:00')
  assert.equal(
    parseTimestamp('2026-11-02T14:03:00'),
    Date.parse('2026-11-02T13:03:00Z'),
  )
  assert.equal(isStale(staleData, now), true)

  // Falls back to ads.generated_at when status lacks fetched_until.
  const fallback = {
    ...staleData,
    status: { fetched_until: null, runs: [] },
  }
  assert.equal(freshnessAt(fallback), '2026-11-02T23:25:00+00:00')
  assert.equal(isStale(fallback, now), false)
})

test('required skills weight higher in stackFit while staying backwards compatible', () => {
  const mkRow = (id: string, features: string[], required?: string[]): Row => ({
    ad: ad(id),
    features,
    ...(required ? { required } : {}),
  })
  // Without required: identical unweighted shares (2 of 3 = 0.667 -> possible).
  const legacy = mkRow('1', ['Python', 'SQL', 'Docker'])
  assert.equal(stackFit(legacy, ['Python', 'SQL'])?.class, 'possible')

  // With required=['Python', 'SQL']: matching both required (4/5 = 0.8) upgrades to strong,
  // while matching 1 required + 1 preferred (3/5 = 0.6) stays possible.
  const structured = mkRow('2', ['Python', 'SQL', 'Docker'], ['Python', 'SQL'])
  assert.equal(stackFit(structured, ['Python', 'SQL'])?.class, 'strong')
  assert.equal(stackFit(structured, ['Python', 'Docker'])?.class, 'possible')
})

test('work_mode, clearance and language facts parse cleanly and filter in query.ts', () => {
  const d = {
    ads: {
      ads: [
        ad('1', { workplace_model: 'Hybridarbete' }),
        ad('2'),
        ad('3', { workplace_model: 'Arbete på plats' }),
      ],
    },
    features: {
      features: [{ name: 'Python' }, { name: 'SQL' }, { name: 'Docker' }],
      ads: { '1': [0, 1, 2], '2': [0, 1], '3': [0] },
      facts: {
        '1': {
          role: 'data_engineering',
          required: ['Python', 'SQL'],
          preferred: ['Docker'],
          languages: ['sv', 'en'],
          clearance: true,
        } satisfies AdFeatures,
        '2': {
          role: 'data_engineering',
          remote: true,
        },
      },
      intermediaries: [],
    },
  } as unknown as Delivered

  const list = rows(d, {})
  const r1 = list.find((r) => r.ad.id === '1')!
  const r2 = list.find((r) => r.ad.id === '2')!
  const r3 = list.find((r) => r.ad.id === '3')!

  assert.equal(r1.work_mode, 'hybrid')
  assert.deepEqual(r1.required, ['Python', 'SQL'])
  assert.deepEqual(r1.preferred, ['Docker'])
  assert.deepEqual(r1.languages, ['sv', 'en'])
  assert.equal(r1.clearance, true)
  // Legacy remote: true maps to work_mode 'remote', and workplace_model maps to 'onsite'.
  assert.equal(r2.work_mode, 'remote')
  assert.equal(r3.work_mode, 'onsite')

  assert.deepEqual(ids(search(list, q({ work: 'hybrid' }))), ['1'])
  assert.deepEqual(ids(search(list, q({ work: 'remote' }))), ['2'])
  assert.deepEqual(ids(search(list, q({ work: 'onsite' }))), ['3'])
  assert.deepEqual(ids(search(list, q({ no_clearance: '1' }))), ['2', '3'])

  const counts = facetCounts(list, DEFAULT_QUERY)
  assert.equal(counts.work.get('hybrid'), 1)
  assert.equal(counts.work.get('remote'), 1)
  assert.equal(counts.work.get('onsite'), 1)
  assert.equal(counts.no_clearance.get('1'), 2)

  const roundTrip = parseQuery(
    new URLSearchParams('work=hybrid&no_clearance=1'),
    list,
  )
  assert.equal(roundTrip.work, 'hybrid')
  assert.equal(roundTrip.no_clearance, '1')
  assert.equal(isFiltered(roundTrip), true)
  assert.equal(
    queryParams(new URLSearchParams(), roundTrip).toString(),
    'work=hybrid&no_clearance=1',
  )
})

test('0-3 years filter, skill match any/all and required/preferred, and parseFacts range preservation', () => {
  const d = {
    ads: {
      ads: [ad('1'), ad('2'), ad('3'), ad('4'), ad('5')],
    },
    features: {
      features: [{ name: 'Python' }, { name: 'SQL' }, { name: 'Databricks' }],
      ads: {
        '1': [0, 1, 2],
        '2': [0],
        '3': [1],
        '4': [0, 1],
        '5': [2],
      },
      facts: {
        '1': {
          role: 'data_engineering',
          years_min: 1,
          years_max: 3,
          years: 3,
          experience_level: 'junior',
          required: ['Python', 'SQL'],
          preferred: ['Databricks'],
        },
        '2': {
          role: 'data_engineering',
          years_min: 2,
          years_max: 4,
          years: 4,
          experience_level: 'mid',
          required: ['Python'],
        },
        '3': {
          role: 'bi',
          years_min: 4,
          years_max: 6,
          years: 6,
          experience_level: 'senior',
          senior: true,
          required: ['SQL'],
        },
        '4': {
          role: 'data_analysis',
          junior: true,
          preferred: ['SQL'],
        },
        // Ad 5 has unknown experience: must NOT pass up_to_3
        '5': {
          role: 'data_engineering',
        },
      },
      intermediaries: [],
    },
  } as unknown as Delivered

  const list = rows(d, {})
  assert.equal(list[0].facts?.years_min, 1)
  assert.equal(list[0].facts?.years_max, 3)
  assert.equal(list[0].facts?.experience_level, 'junior')

  // 0-3 years: includes 1 (1-3 yrs), 2 (2-4 yrs, lower bound <= 3), 4 (junior wording);
  // excludes 3 (senior & 4-6 yrs) and 5 (unknown years).
  assert.deepEqual(ids(search(list, q({ level: 'up_to_3' }))).sort(), [
    '1',
    '2',
    '4',
  ])

  // Match all vs Match any; ad 1 with Python+SQL+Databricks appears exactly once.
  assert.deepEqual(
    ids(search(list, q({ skill: 'Python,SQL', skill_mode: '' }))).sort(),
    ['1', '4'],
  )
  assert.deepEqual(
    ids(search(list, q({ skill: 'Python,SQL', skill_mode: 'any' }))).sort(),
    ['1', '2', '3', '4'],
  )

  // Required vs preferred strength filtering
  assert.deepEqual(
    ids(search(list, q({ skill: 'SQL', skill_strength: 'required' }))).sort(),
    ['1', '3'],
  )
  assert.deepEqual(
    ids(search(list, q({ skill: 'SQL', skill_strength: 'preferred' }))).sort(),
    ['4'],
  )
})

test('grouping: industry default, subgroup collision guard, Not specified, multi-group filter, and exact totals', () => {
  const d = {
    ads: {
      ads: [
        ad('1', { organisation_number: '5560000001', employer: 'Bank AB' }),
        ad('2', { organisation_number: '5560000002', employer: 'Factory AB' }),
        ad('3', { organisation_number: null, employer: 'Unknown Org AB' }),
        ad('4', { organisation_number: '5560000001', employer: 'Bank AB' }),
      ],
    },
    features: {
      features: [{ name: 'SQL' }],
      ads: { '1': [0], '2': [0], '3': [0], '4': [0] },
      facts: {
        '1': {
          role: 'data_engineering',
          experience_level: 'junior',
          junior: true,
        },
        '2': { role: 'bi', experience_level: 'senior', senior: true },
        '3': { role: 'data_engineering' }, // missing seniority
        '4': { role: 'data_analysis', years: 3, experience_level: 'mid' },
      },
      intermediaries: [],
    },
  } as unknown as Delivered

  const employers = {
    months: [],
    method: 'test',
    employers: {
      '5560000001': {
        name: 'Bank AB',
        sector: 'company',
        ads: 2,
        open: 2,
        first: '2026-01-01',
        last: '2026-10-01',
        months: [],
        roles: [],
        features: [],
        municipalities: [],
        median_days_up: null,
        section: { code: 'L', text: 'Finans och försäkring' },
      },
      '5560000002': {
        name: 'Factory AB',
        sector: 'company',
        ads: 1,
        open: 1,
        first: '2026-01-01',
        last: '2026-10-01',
        months: [],
        roles: [],
        features: [],
        municipalities: [],
        median_days_up: null,
        section: { code: 'C', text: 'Tillverkning' },
      },
    },
  } as unknown as Employers

  const list = rows(d, {})
  assert.equal(resolveSubgroupDim('industry', 'industry'), 'none')
  assert.equal(resolveSubgroupDim(undefined, 'seniority'), 'none')
  assert.equal(resolveSubgroupDim(undefined, 'industry'), 'seniority')

  const groups = buildGroups(list, 'industry', 'seniority', 'size', employers)
  assert.equal(
    groups.reduce((s, g) => s + g.count, 0),
    list.length,
  )
  const seenIds = groups.flatMap((g) => g.rows.map((r) => r.ad.id))
  assert.equal(new Set(seenIds).size, list.length)
  assert.ok(groups.some((g) => g.key === MISSING_GROUP && g.count === 1))
  for (const g of groups) {
    assert.equal(
      g.subgroups.reduce((s, sg) => s + sg.count, 0),
      g.count,
    )
  }

  // Multi-group selection (Finance + Not specified)
  const picked = filterByGroups(
    list,
    'industry',
    ['L', MISSING_GROUP],
    employers,
  )
  assert.deepEqual(ids(picked).sort(), ['1', '3', '4'])

  // Sort by name pins Not specified last
  const byName = listGroupOptions(list, 'industry', 'name', employers)
  assert.equal(byName[byName.length - 1].key, MISSING_GROUP)
})

test('newMatches: Stockholm calendar boundaries, cross-posting dedup, unknown published, and match reasons', () => {
  // Europe/Stockholm midnight boundary in winter (CET = UTC+1):
  // 2026-12-05T23:30:00Z is 2026-12-06 00:30:00 Stockholm time -> "Today" on 2026-12-06!
  assert.equal(stockholmDay('2026-12-05T23:30:00Z'), '2026-12-06')
  assert.equal(stockholmDay('2026-12-05T22:30:00Z'), '2026-12-05')
  assert.equal(
    inPublishedWindow('2026-12-05T23:30:00Z', '1', '2026-12-06'),
    true,
  )
  assert.equal(
    inPublishedWindow('2026-12-05T22:30:00Z', '1', '2026-12-06'),
    false,
  )
  assert.equal(
    inPublishedWindow('2026-12-05T22:30:00Z', '7', '2026-12-06'),
    true,
  )
  // Unknown publication date stays outside published count
  assert.equal(inPublishedWindow(null, '30', '2026-12-06'), false)

  const d = {
    ads: {
      ads: [
        ad('101', {
          headline: 'Data Engineer',
          employer: 'Nordic Bank AB',
          municipality: 'Stockholm',
          published: '2026-12-05T23:30:00Z', // Today in Stockholm (2026-12-06)
        }),
        ad('102', {
          headline: 'Cross-posted Analyst',
          employer: 'Nordic Bank AB',
          municipality: 'Stockholm',
          published: '2026-12-02T10:00:00', // Original pub 4 days ago (in 7d)
        }),
        ad('103', {
          headline: 'Old Reposted Role',
          employer: 'Old Corp AB',
          municipality: 'Stockholm',
          published: '2026-11-20T10:00:00', // Original pub 16 days ago (outside 7d)
        }),
        ad('104', {
          headline: 'Closed Role',
          employer: 'Nordic Bank AB',
          municipality: 'Stockholm',
          published: '2026-12-05T10:00:00',
          removed_at: '2026-12-05T12:00:00', // Closed
        }),
        ad('105', {
          headline: 'Unknown Pub Date Role',
          employer: 'Nordic Bank AB',
          municipality: 'Stockholm',
          published: null, // Unknown published date -> excluded from published count
        }),
      ],
    },
    links: {
      ads: [
        // Cross-posting of 102 with later repost date
        {
          link_id: 'dup-102',
          headline: 'Cross-posted Analyst',
          employer: 'Nordic Bank AB',
          municipality: 'Stockholm',
          region: 'Stockholms län',
          employment_type: null,
          published: '2026-12-05T14:00:00',
          first_seen: '2026-12-05T14:05:00+00:00',
          application_deadline: null,
          features: ['Python', 'SQL'],
          facts: { role: 'data_analysis', years_min: 1, years_max: 3 },
          links: [{ site: 'thehub.io', url: 'https://thehub.io/102' }],
        },
        // Cross-posting of 103 reposted yesterday, but original pub was Nov 20 -> must NOT enter 7d
        {
          link_id: 'dup-103',
          headline: 'Old Reposted Role',
          employer: 'Old Corp AB',
          municipality: 'Stockholm',
          region: 'Stockholms län',
          employment_type: null,
          published: '2026-12-05T14:00:00',
          first_seen: '2026-12-05T14:05:00+00:00',
          application_deadline: null,
          features: ['Python', 'SQL'],
          facts: { role: 'data_engineering', years_min: 1, years_max: 3 },
          links: [{ site: 'thehub.io', url: 'https://thehub.io/103' }],
        },
      ],
    },
    features: {
      features: [{ name: 'SQL' }, { name: 'Python' }],
      ads: {
        '101': [0, 1],
        '102': [0],
        '103': [0, 1],
        '104': [0, 1],
        '105': [0, 1],
      },
      facts: {
        '101': {
          role: 'data_engineering',
          years_min: 1,
          years_max: 3,
          required: ['SQL'],
          preferred: ['Python'],
        },
        '102': {
          role: 'data_analysis',
          years_min: 1,
          years_max: 2,
          required: ['SQL'],
        },
        '103': { role: 'data_engineering', years_min: 1, years_max: 3 },
        '104': { role: 'data_engineering', years_min: 1, years_max: 3 },
        '105': { role: 'data_engineering', years_min: 1, years_max: 3 },
      },
      intermediaries: [],
    },
  } as unknown as Delivered

  const list = rows(d, {})
  const deduped = openUniqueVacancies(list)
  // 104 removed; dup-102 merged into 102; dup-103 merged into 103 keeping original Nov 20 date
  assert.deepEqual(ids(deduped).sort(), ['101', '102', '103', '105'])
  assert.equal(
    deduped.find((r) => r.ad.id === '103')?.ad.published,
    '2026-11-20T10:00:00',
  )

  // Reason formatting
  const r101 = deduped.find((r) => r.ad.id === '101')!
  assert.ok(isStackMatch(r101, ['Python', 'SQL']))
  assert.equal(
    matchReason(r101, ['Python', 'SQL']),
    'SQL required · Python preferred',
  )

  // 7-day window on 2026-12-06: only 101 and 102 qualify (strongest first: 101 before 102)
  const matched7 = search(
    list,
    q({
      stack: 'Python,SQL',
      place: 'Stockholm',
      level: 'up_to_3',
      pub: '7',
      match: '1',
    }),
    '2026-12-06',
  )
  assert.deepEqual(ids(matched7), ['101', '102'])
})

test('parseAdSections structures Swedish/English ads without dropping prose or key-value facts', () => {
  const raw = [
    'Om rollen',
    'Vi bygger moderna dataplattformar.',
    '',
    'Arbetsuppgifter:',
    '- Bygga pipelines',
    '- Skriva SQL',
    '',
    'Kompetenser och erfarenheter: Ett par års erfarenhet av Python.',
    'Erfarenhet av Python och SQL.',
    'Vi erbjuder 30 dagars semester.',
    'I rollen arbetar du nära kundens arkitekter.',
    '',
    'Meriterande',
    '• Microsoft Fabric',
    '• dbt',
    '',
    'Startdatum: Omgående',
    'Omfattning: Heltid',
    'Kontakt: anna@bolag.se',
  ].join('\n')

  const secs = parseAdSections(raw)
  assert.deepEqual(
    secs.map((s) => s.key),
    ['overview', 'tasks', 'requirements', 'meritorious', 'practical'],
  )
  const flattened = secs
    .flatMap((s) =>
      s.blocks.flatMap((b) => (b.kind === 'ul' ? b.items : [b.text])),
    )
    .join('\n')
  for (const phrase of [
    'Vi bygger moderna dataplattformar.',
    'Bygga pipelines',
    'Skriva SQL',
    'Ett par års erfarenhet av Python.',
    'Erfarenhet av Python och SQL.',
    'Vi erbjuder 30 dagars semester.',
    'I rollen arbetar du nära kundens arkitekter.',
    'Microsoft Fabric',
    'dbt',
    'Startdatum: Omgående',
    'Omfattning: Heltid',
    'Kontakt: anna@bolag.se',
  ]) {
    assert.ok(flattened.includes(phrase), `missing phrase: ${phrase}`)
  }
})

test('openUniqueVacancies keeps same-title distinct requisition IDs separate and preserves saved state across 3-site merges', () => {
  const mk = (
    id: string,
    headline: string,
    url: string,
    sourceKind: 'platsbanken' | 'job_links' | 'ats',
    published: string | null,
    mine?: 'saved',
  ): Row => ({
    ad: {
      id,
      headline,
      employer: 'Acme AB',
      organisation_number: '5560000001',
      municipality: 'Stockholm',
      region: 'Stockholms län',
      occupation: null,
      employment_type: null,
      working_hours: null,
      published,
      changed: null,
      first_seen: '2026-12-01',
      application_deadline: null,
      removed_at: null,
      duplicate_of: null,
      source_url: url,
      application_url: url,
      expired: false,
    },
    mine,
    source_kind: sourceKind,
    external:
      sourceKind === 'platsbanken' ? undefined : [{ site: sourceKind, url }],
  })

  // 1) Three-site vacancy (Platsbanken + JobAd Links + ATS) -> 1 canonical card with 3 sources & saved preserved
  const threeSite = openUniqueVacancies([
    mk(
      'pb-1',
      'Data Engineer',
      'https://career.acme.se/jobs/8800100-data-engineer',
      'platsbanken',
      '2026-12-04',
    ),
    mk(
      'links-1',
      'Data Engineer',
      'https://thehub.io/jobs/abc',
      'job_links',
      '2026-12-02',
      'saved',
    ),
    mk(
      'ats-1',
      'Data Engineer',
      'https://career.acme.se/jobs/8800100-data-engineer',
      'ats',
      '2026-12-01',
    ),
  ])
  assert.equal(threeSite.length, 1)
  assert.equal(threeSite[0].ad.id, 'pb-1')
  assert.equal(threeSite[0].ad.published, '2026-12-01')
  assert.equal(threeSite[0].mine, 'saved')
  assert.equal(threeSite[0].sources?.length, 3)
  assert.deepEqual(threeSite[0].merged_ids, ['pb-1', 'links-1', 'ats-1'])

  // 2) Two same-title jobs in Stockholm with distinct requisition IDs -> MUST stay separate
  const distinctReqs = openUniqueVacancies([
    mk(
      'ats-req-1',
      'Senior Data Engineer',
      'https://career.acme.se/jobs/8800201-senior-data-engineer',
      'ats',
      '2026-12-01',
    ),
    mk(
      'ats-req-2',
      'Senior Data Engineer',
      'https://career.acme.se/jobs/8800202-senior-data-engineer',
      'ats',
      '2026-12-02',
    ),
  ])
  assert.equal(distinctReqs.length, 2)
  assert.deepEqual(distinctReqs.map((r) => r.ad.id).sort(), [
    'ats-req-1',
    'ats-req-2',
  ])
})

test('evaluateTechnicalFit satisfies all 5 acceptance cases and monotonic skill addition', () => {
  const profile = ['Python', 'SQL', 'Azure']
  const mkRow = (id: string, features: string[], brief: string): Row => ({
    ad: {
      id,
      headline: 'Data Engineer',
      employer: 'Test AB',
      organisation_number: '5560000001',
      municipality: 'Stockholm',
      region: 'Stockholms län',
      occupation: null,
      employment_type: null,
      working_hours: null,
      published: '2026-12-05',
      changed: null,
      first_seen: '2026-12-05',
      application_deadline: null,
      removed_at: null,
      duplicate_of: null,
      source_url: `https://example.org/${id}`,
      application_url: `https://example.org/${id}`,
      expired: false,
    },
    features,
    brief,
  })

  // Case 1: "Python and SQL required" -> strong technical match, both covered
  const c1 = evaluateTechnicalFit(
    mkRow('c1', ['Python', 'SQL'], 'Python and SQL required.'),
    profile,
  )
  assert.equal(c1.eligible, true)
  assert.equal(c1.tier, 'strong')
  assert.equal(c1.requiredCoverage, 'full')
  assert.equal(c1.coveredRequired, 2)
  assert.equal(c1.totalRequired, 2)

  // Case 2: "Python or R required" -> alternative fully covered by Python
  const c2 = evaluateTechnicalFit(
    mkRow('c2', ['Python', 'R'], 'Python or R required.'),
    profile,
  )
  assert.equal(c2.eligible, true)
  assert.equal(c2.tier, 'strong')
  assert.equal(c2.requiredCoverage, 'full')
  assert.equal(c2.coveredRequired, 1)
  assert.equal(c2.totalRequired, 1)

  // Case 3: "Python and Kubernetes required" -> partial match, Kubernetes missing
  const c3 = evaluateTechnicalFit(
    mkRow('c3', ['Python', 'Kubernetes'], 'Python and Kubernetes required.'),
    profile,
  )
  assert.equal(c3.eligible, true)
  assert.equal(c3.tier, 'partial')
  assert.equal(c3.requiredCoverage, 'partial')
  assert.deepEqual(c3.missingRequired, ['Kubernetes'])

  // Case 4: "Java required. Our wider team uses Python" -> contextual Python does NOT qualify
  const c4 = evaluateTechnicalFit(
    mkRow(
      'c4',
      ['Java', 'Python'],
      'Java required. Our wider team uses Python.',
    ),
    profile,
  )
  assert.equal(c4.eligible, false)
  assert.equal(c4.tier, 'outside')
  assert.deepEqual(c4.contextualOnly, ['Python'])

  // Case 5: "Azure is a plus" with no explicit requirements -> preferred-skill match, required unknown
  const c5 = evaluateTechnicalFit(
    mkRow('c5', ['Azure'], 'Azure is a plus.'),
    profile,
  )
  assert.equal(c5.eligible, true)
  assert.equal(c5.tier, 'preferred')
  assert.equal(c5.requiredCoverage, 'unknown')
  assert.deepEqual(c5.matchedPreferred, ['Azure'])

  // Monotonicity: adding React must preserve eligibility and maintain or improve score on all earlier jobs
  const wider = [...profile, 'React']
  for (const [row, prev] of [
    [mkRow('c1', ['Python', 'SQL'], 'Python and SQL required.'), c1],
    [mkRow('c2', ['Python', 'R'], 'Python or R required.'), c2],
    [
      mkRow('c3', ['Python', 'Kubernetes'], 'Python and Kubernetes required.'),
      c3,
    ],
    [mkRow('c5', ['Azure'], 'Azure is a plus.'), c5],
  ] as const) {
    const next = evaluateTechnicalFit(row, wider)
    assert.equal(next.eligible, true)
    assert.ok(next.score >= prev.score)
  }
})

test('contractLinks: explicit assignment, competing contracts, generic rejection, republish, buyer guard, framework vs call-off, undated & historical eval', () => {
  const mkAward = (pub: string, over: Partial<Award> = {}): Award => ({
    publication_number: pub,
    published: '2026-09-01',
    decided: '2026-08-28',
    signed: null,
    buyer: 'Huddinge kommun',
    buyer_number: '2120000068',
    lots: 1,
    winners: 1,
    framework: false,
    value: 4_500_000,
    currency: 'SEK',
    source: 'eforms',
    title: 'Support och förvaltning av W3D3 dokumenthantering',
    kind: 'signed',
    url: `https://ted.europa.eu/en/notice/-/detail/${pub}`,
    place: { scope: 'counties', counties: ['Stockholms län'] },
    roles: [['systems_developer', 'förvaltning']],
    ...over,
  })

  const supplierOrg: Organisation = {
    name: 'Nexer AB',
    name_source: 'ads',
    legal_name: 'Nexer AB',
    aliases: [],
    sector: 'company',
    intermediary: true,
    open: { ads: 5, elsewhere: 0, career_board: null },
    last_ad: '2026-10-01',
    career_boards: 0,
    awards: [
      mkAward('111111-2026'),
      mkAward('222222-2026', {
        published: '2026-09-10',
        decided: '2026-09-08',
        buyer: 'Nacka kommun',
        buyer_number: '2120000167',
        title: 'Förvaltning av W3D3 ärendehantering',
      }),
      mkAward('333333-2026', {
        published: '2026-09-05',
        decided: '2026-09-04',
        buyer: 'Finansinspektionen',
        buyer_number: '2021004227',
        framework: true,
        kind: 'framework',
        title: 'Ramavtal it-resurskonsulter Azure Stockholm',
      }),
      mkAward('444444-2026', {
        published: '2026-09-12',
        decided: '2026-09-11',
        buyer: 'Finansinspektionen',
        buyer_number: '2021004227',
        framework: false,
        kind: 'award',
        title: 'Avrop 12 Rapporteringsportal XBRL',
      }),
      mkAward('555555-2026', {
        published: '2026-11-25', // Incomplete 60d follow-up window on 2026-12-06
        decided: '2026-11-20',
        buyer: 'Solna stad',
        buyer_number: '2120000183',
        title: 'Nytt HR-system',
      }),
    ],
  }

  const orgs: Organisations = {
    generated_at: '2026-12-06T12:00:00Z',
    sources: {
      ads: '2026-12-06',
      elsewhere: null,
      career_board: null,
      ted: '2026-12-06',
    },
    organisations: { '5564519345': supplierOrg },
  }

  const mkRow = (
    id: string,
    over: Partial<Ad> = {},
    role = 'systems_developer',
  ): Row => ({
    ad: ad(id, {
      organisation_number: '5564519345',
      employer: 'Nexer AB',
      municipality: 'Stockholm',
      region: 'Stockholms län',
      published: '2026-09-21T10:00:00',
      first_seen: '2026-09-21T10:05:00Z',
      ...over,
    }),
    facts: { role, years_min: 1, years_max: 2, junior: true } as Facts,
    features: ['Azure', 'SQL'],
  })

  // 1. Explicit named assignment -> 'hiring_for_contract' with supporting excerpt & exact interval
  const rExplicit = mkRow('ex1', { headline: 'Systemutvecklare W3D3' })
  const explicitText =
    'Vi söker en junior utvecklare till vårt nya uppdrag hos Huddinge kommun för förvaltning av W3D3 dokumenthantering.'
  const res1 = linksForVacancy(rExplicit, orgs, explicitText)
  assert.equal(res1.primary?.level, 'hiring_for_contract')
  assert.equal(res1.primary?.publicationNumber, '111111-2026')
  assert.ok(res1.primary?.excerpt?.includes('Huddinge kommun'))
  assert.equal(
    intervalLabel(res1.primary!),
    'Published 24 days after award decision',
  )

  // 2. Two similar W3D3 contracts won by same supplier -> BOTH competing candidates preserved!
  const rCompeting = mkRow('ex2', { headline: 'Junior W3D3-utvecklare' })
  const res2 = linksForVacancy(
    rCompeting,
    orgs,
    'Du arbetar med W3D3 i kommunal förvaltning i Stockholms län.',
  )
  assert.ok(res2.linked.length >= 2)
  assert.ok(res2.linked.some((l) => l.publicationNumber === '111111-2026'))
  assert.ok(res2.linked.some((l) => l.publicationNumber === '222222-2026'))

  // 3. Unrelated ad with generic tech stack ("Azure" + "Stockholm") -> MUST NOT be 'likely_contract_match'
  const rGeneric = mkRow('ex3', { headline: 'Azure Developer Stockholm' })
  const res3 = linksForVacancy(
    rGeneric,
    orgs,
    'We build modern Azure cloud platforms in Stockholm using SQL and CI/CD.',
  )
  assert.equal(res3.linked.length, 0)
  assert.ok(res3.timelineOnly.length > 0)

  // 4. Existing ad republished after award (first_seen before award) -> excluded from post-award links
  const rRepub = mkRow('ex4', {
    headline: 'Azure Developer',
    published: '2026-09-25T10:00:00',
    first_seen: '2026-07-01T10:00:00Z',
  })
  const res4 = linksForVacancy(rRepub, orgs, 'General consulting role.')
  assert.equal(res4.linked.length, 0)
  assert.equal(res4.timelineOnly.length, 0)

  // 5. Buyer mistaken for hiring supplier -> rejected (0 links)
  const rBuyer = mkRow('ex5', {
    organisation_number: '2120000068',
    employer: 'Huddinge kommun',
    headline: 'W3D3-förvaltare',
  })
  const res5 = linksForVacancy(
    rBuyer,
    orgs,
    'Huddinge kommun söker W3D3-förvaltare.',
  )
  assert.equal(res5.linked.length, 0)
  assert.equal(res5.timelineOnly.length, 0)

  // 6. Framework agreement vs specific call-off: framework stays timeline-only, call-off promotes to likely
  const rCallOff = mkRow('ex6', {
    headline: 'Utvecklare Rapporteringsportal XBRL',
    published: '2026-09-28T10:00:00',
    first_seen: '2026-09-28T10:05:00Z',
  })
  const res6 = linksForVacancy(
    rCallOff,
    orgs,
    'Uppdrag kring Rapporteringsportal och XBRL för Finansinspektionen.',
  )
  const callOffLink = res6.linked.find(
    (l) => l.publicationNumber === '444444-2026',
  )
  const frameworkLink = res6.timelineOnly.find(
    (l) => l.publicationNumber === '333333-2026',
  )
  assert.equal(callOffLink?.contractKind, 'call_off')
  assert.equal(callOffLink?.level, 'likely_contract_match')
  assert.equal(frameworkLink?.contractKind, 'framework')
  assert.equal(frameworkLink?.level, 'advertised_after_award')

  // 7. Unknown publication date & duplicate sources -> deduplicated, undated kept separate in timeline
  const rUndated = mkRow('ex7', { published: null })
  const timelines = buildEmployerTimelines(
    '5564519345',
    supplierOrg,
    [rExplicit, rExplicit, rUndated],
    { ex1: explicitText },
  )
  const t1 = timelines.find(
    (t) => t.award.publication_number === '111111-2026',
  )!
  assert.equal(t1.afterAds.length, 1) // duplicate ex1 deduplicated
  assert.equal(t1.undatedAds.length, 1) // undated kept separate

  // 8. Chronological historical evaluation: separates incomplete follow-up & measures follow-up rate
  const hist = evaluateContractSignals(
    orgs,
    [rExplicit, rCallOff],
    '2026-12-06',
    60,
    { ex1: explicitText, ex6: 'Rapporteringsportal XBRL Finansinspektionen' },
  )
  assert.equal(hist.eligibleContracts, 4) // 555555-2026 (Nov 25) excluded as incompleteFollowUp
  assert.equal(hist.incompleteFollowUp, 1)
  assert.equal(hist.followedByRelevantAd, 4)
  assert.equal(hist.linkedToContract, 3) // 111111 (confirmed), 222222 (competing W3D3 likely), 444444 (call-off likely); framework 333333 excluded
  assert.equal(hist.followedByJuniorAd, 4)
  assert.ok(hist.medianDaysToFirstAd != null && hist.medianDaysToFirstAd > 0)
})

test('junior_friendly filter NEVER bypasses explicit occupation/role filters (Sprint 3.14.2)', () => {
  const ec = {
    assessment: 'likely_accessible' as const,
    score: 0.85,
    signals: ['open_to_new'],
    quote: 'Vi välkomnar nyexaminerade och juniora kandidater.',
    model_version: 'early-career-v1.2',
  }
  const d = delivered(
    [
      ad('10', {
        headline: 'Data Engineer — Stockholm',
        municipality: 'Stockholm',
      }),
      ad('11', {
        headline: 'Data Engineer (Mid, accessible)',
        municipality: 'Stockholm',
      }),
      ad('12', {
        headline: 'IT-tekniker / Servicedesk',
        municipality: 'Stockholm',
      }),
      ad('13', { headline: 'Systemutvecklare C#', municipality: 'Stockholm' }),
      ad('14', { headline: 'Senior Data Engineer', municipality: 'Stockholm' }),
    ],
    {
      '10': { role: 'data_engineering', junior: true, early_career: ec },
      '11': { role: 'data_engineering', early_career: ec },
      '12': { role: 'it_support', junior: true, early_career: ec },
      '13': { role: 'software', early_career: ec },
      '14': { role: 'data_engineering', senior: true },
    },
  )
  const list = rows(d, {})
  const res = search(list, {
    ...DEFAULT_QUERY,
    list: 'all',
    role: 'data_engineer',
    level: 'junior',
    junior_friendly: '1',
    place: 'Stockholm',
  })
  const ids = res.map((r) => r.ad.id).sort()
  // With VITE_ENABLE_EARLY_CAREER off by default, only explicit junior DE (10) passes;
  // IT support (12), software (13) and senior DE (14) MUST be excluded.
  assert.deepEqual(ids, ['10'])

  // Even without a level filter, role='data_engineer' + junior_friendly='1' NEVER leaks it_support (12) or software (13).
  const noLevel = search(list, {
    ...DEFAULT_QUERY,
    list: 'all',
    role: 'data_engineer',
    junior_friendly: '1',
    place: 'Stockholm',
  })
  assert.deepEqual(noLevel.map((r) => r.ad.id).sort(), ['10', '11', '14'])
})
