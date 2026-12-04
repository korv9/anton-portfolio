/** The job assistant's desk: rows and marks, list tabs, filters, sorting and the ad lead. */
import { test } from 'node:test'
import assert from 'node:assert/strict'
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
} from '../../src/job-assistant/model.ts'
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
} from '../../src/job-assistant/query.ts'
import { stackFit } from '../../src/job-assistant/stack.ts'
import {
  createSyncQueue,
  merge,
  type SyncStore,
} from '../../src/job-assistant/mine.ts'
import { inProfile, placeOf } from '../../src/job-assistant/scope.ts'
import { CORE, coreShares } from '../../src/job-assistant/shares.ts'
import { similar } from '../../src/job-assistant/similar.ts'
import { deadlines } from '../../src/job-assistant/ics.ts'
import { parseHash } from '../../src/router.ts'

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

test('the route has its own page and the withdrawn job addresses still redirect', () => {
  assert.equal(parseHash('#jobs').page, 'jobs')
  assert.equal(parseHash('#jobs?ad=1&list=saved').page, 'jobs')
  assert.notEqual(parseHash('#jobb-it').page, 'jobs')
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
      '2': { role: 'data_engineering', remote: true, junior: true },
      '3': { role: 'data_engineering' },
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

test('place, role and seniority narrow the list and count their options', () => {
  const all = board()
  const inAll = (extra: Partial<typeof DEFAULT_QUERY>) =>
    ids(search(all, q({ list: 'all', ...extra })))
  assert.deepEqual(inAll({ place: 'Solna' }), ['2'])
  assert.deepEqual(inAll({ work: 'remote' }), ['2'])
  assert.deepEqual(inAll({ role: 'bi_developer' }), ['1'])
  assert.deepEqual(inAll({ level: 'junior' }), ['2'])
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
  // A renamed technology keeps its old link; a name in q still searches the text.
  const p = (s: string) => new URLSearchParams(s)
  assert.equal(parseQuery(p('skill=Fabric')).skill, 'Microsoft Fabric')
  assert.equal(parseQuery(p('skill=Fabric,SQL')).skill, 'Microsoft Fabric,SQL')
  assert.equal(parseQuery(p('q=Exempel AB')).q, 'Exempel AB')
})

test('role and place are the entry: Stockholms län by default, the whole country by choice', () => {
  const all = board()
  const p = (s: string) => parseQuery(new URLSearchParams(s), all)
  // No place chosen is Stockholms län; the address leaves the default out.
  assert.equal(placeOf(p('').place), 'Stockholms län')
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
