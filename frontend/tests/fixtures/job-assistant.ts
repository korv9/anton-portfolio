/**
 * Synthetic job-search files for the #jobs spec: invented ads, their technologies and texts in
 * the shape of platform/gold/job_assistant/export.py and features.py, dated relative to the test run.
 * Never published.
 */
const day = (offset: number) => {
  const d = new Date(Date.now() + offset * 86_400_000)
  // The site's day is Stockholm's, which is ahead of UTC around midnight.
  return new Intl.DateTimeFormat('sv-SE', {
    timeZone: 'Europe/Stockholm',
  }).format(d)
}
const PLACES = ['Stockholm', 'Solna', 'Göteborg', 'Malmö']
const COUNTIES: Record<string, string> = {
  Stockholm: 'Stockholms län',
  Solna: 'Stockholms län',
  Göteborg: 'Västra Götalands län',
  Malmö: 'Skåne län',
}
// The role category each title reads as (platform/helpers/job_roles.py).
const ROLES = [
  'data_engineering',
  'analytics_engineering',
  'python_backend',
  'bi',
  'ml_engineering',
  'data_analysis',
]
const TITLES = [
  'Data Engineer',
  'Analytics Engineer',
  'Python-utvecklare',
  'BI-utvecklare',
  'ML Engineer',
  'Dataanalytiker',
]

/** An employer of employers.json with n Data/IT ads, all open. */
const employer = (n: number) => ({
  sector: 'company' as const,
  ads: n,
  open: n,
  first: day(-30),
  last: day(0),
  months: [] as number[],
  features: [] as [string, number][],
  median_days_up: null,
})

export function jobAssistantFixture() {
  const ads = Array.from({ length: 30 }, (_, i) => ({
    id: String(1000 + i),
    headline: `${TITLES[i % TITLES.length]} ${i + 1}`,
    employer: `Testbolag ${String.fromCharCode(65 + (i % 6))} AB`,
    // Testbolag A AB's ads carry its number, so `org` filters on it whatever name an ad uses.
    organisation_number: i % 6 === 0 ? '5560000001' : null,
    municipality: PLACES[i % PLACES.length],
    region: COUNTIES[PLACES[i % PLACES.length]],
    occupation: 'Mjukvaru- och systemutvecklare m.fl.',
    employment_type: i % 3 ? 'Vanlig anställning' : 'Behovsanställning',
    working_hours: 'Heltid',
    published: `${day(-(i % 9))}T08:00:00`,
    changed: null,
    first_seen: `${day(-(i % 9))}T08:05:00+00:00`,
    application_deadline: i % 4 ? `${day(3 + i)}T23:59:59` : null,
    removed_at: null,
    duplicate_of: null,
    source_url: `https://arbetsformedlingen.se/platsbanken/annonser/${1000 + i}`,
    application_url: null,
    content_hash: 'x',
    expired: false,
  }))
  const head = { schema_version: 1, generated_at: new Date().toISOString() }
  // Every ad names dbt and Kubernetes; every other one SQL as well.
  const features = {
    ...{ schema_version: 1 },
    features: (
      [
        ['dbt', 'platform'],
        ['Kubernetes', 'platform'],
        ['SQL', 'database'],
      ] as const
    ).map(([name, kind]) => ({
      name,
      kind,
      ads: 30,
      share: 0.5,
      open: 30,
      share_recent: null,
      share_before: null,
      roles: [],
    })),
    ads: Object.fromEntries(
      ads.map((a, i) => [a.id, i % 2 ? [0, 1] : [0, 1, 2]]),
    ),
    facts: Object.fromEntries(
      ads.map((a, i) => [
        a.id,
        // Every fifth ad is fully remote.
        { role: ROLES[i % ROLES.length], ...(i % 5 ? {} : { remote: true }) },
      ]),
    ),
  }
  return {
    ads: {
      ...head,
      counts: { current: ads.length, removed: 0, duplicates: 0 },
      ads,
    },
    status: {
      ...head,
      fetched_until: head.generated_at,
      runs: [{ day: day(0), runs: 10, runs_ok: 10, runs_failed: 0 }],
    },
    features,
    // Upcoming roles: one employer with open ads, one without.
    signals: {
      ...head,
      origin: day(0),
      horizon_days: 60,
      gate: { passed: true },
      employers: {
        '5560000001': {
          name: 'Testbolag A AB',
          percent: 72,
          open: 3,
          ats_open: 2,
        },
        '5560000002': {
          name: 'Tyst Bolag AB',
          percent: 41,
          open: 0,
          ats_open: null,
        },
      },
    },
    // What each employer's own ads say: the places and roles the model's signals are placed by.
    employers: {
      ...head,
      months: [],
      method: 'fixture',
      employers: {
        '5560000001': {
          ...employer(5),
          name: 'Testbolag A AB',
          municipalities: [['Stockholm', 5]],
          roles: [['data_engineering', 5]],
        },
        '5560000002': {
          ...employer(2),
          name: 'Tyst Bolag AB',
          municipalities: [['Göteborg', 2]],
          roles: [['bi', 2]],
        },
      },
    },
    // Every legal entity with its one name, what is open per source and its awards.
    organisations: {
      ...head,
      sources: {
        ads: day(0),
        elsewhere: day(0),
        career_board: day(0),
        ted: day(-2),
      },
      unnamed: 0,
      ted_coverage: { notices: 2, eforms: 1 },
      organisations: {
        '5560000001': {
          name: 'Testbolag A AB',
          name_source: 'ads',
          legal_name: 'TESTBOLAG A AKTIEBOLAG',
          aliases: ['Testbolag A AB', 'TESTBOLAG A AKTIEBOLAG'],
          sector: 'company',
          intermediary: false,
          open: { ads: 5, elsewhere: 0, career_board: 2 },
          last_ad: day(0),
          career_boards: 1,
          awards: [
            {
              publication_number: '95-2026',
              published: day(-1),
              decided: day(-30),
              signed: null,
              buyer: 'Riksverket',
              buyer_number: '2021000001',
              lots: 1,
              winners: 1,
              framework: false,
              value: 2000000,
              currency: 'SEK',
              source: 'eforms',
              title: 'Ny webbplats',
              kind: 'award',
              lot_titles: [{ id: 'LOT-0001', title: 'Webbplats' }],
              skills: [],
              url: 'https://ted.europa.eu/en/notice/-/detail/95-2026',
              first_observed: `${day(-1)}T06:00:00+00:00`,
              place: { scope: 'national', counties: [] },
              roles: [['frontend_developer', 'webbplats']],
            },
          ],
          skills: { asked: [['dbt', 5]], open: { dbt: [5, 0, 0] } },
          positions: [
            {
              title: 'Data Engineer',
              url: 'https://jobs.example/testbolag-a/1',
              first_seen: day(-3),
              role: 'data_engineering',
              location: 'Stockholm, Sweden',
              municipality: 'Stockholm',
              county: 'Stockholms län',
            },
            {
              title: 'Data Engineer (remote)',
              url: 'https://jobs.example/testbolag-a/2',
              first_seen: day(-2),
              role: 'data_engineering',
              location: 'Remote',
              municipality: null,
              county: null,
            },
          ],
        },
        '5560000002': {
          name: 'Tyst Bolag AB',
          name_source: 'ted',
          legal_name: null,
          aliases: ['Tyst Bolag AB'],
          sector: 'company',
          intermediary: false,
          open: { ads: 0, elsewhere: 0, career_board: 0 },
          last_ad: null,
          career_boards: 1,
          awards: [
            {
              publication_number: '100-2026',
              published: day(-2),
              decided: day(-40),
              signed: day(-20),
              buyer: 'Testkommunen',
              buyer_number: '2120000001',
              lots: 1,
              winners: 3,
              framework: true,
              value: null,
              currency: null,
              source: 'eforms',
              title: 'Ramavtal dataplattform',
              kind: 'framework',
              lot_titles: [{ id: 'LOT-0002', title: 'Analys och BI' }],
              skills: [{ skill: 'Kubernetes', matched: 'kubernetes' }],
              url: 'https://ted.europa.eu/en/notice/-/detail/100-2026',
              first_observed: `${day(-2)}T06:00:00+00:00`,
              place: { scope: 'counties', counties: ['Stockholms län'] },
              roles: [['data_engineer', 'dataplattform']],
            },
          ],
          skills: { asked: [], open: {} },
        },
        // A supplier known only from TED's search answer: no lots verified, no ads.
        '5560000003': {
          name: 'Sökbolag AB',
          name_source: 'ted',
          legal_name: null,
          aliases: ['Sökbolag AB'],
          sector: 'company',
          intermediary: false,
          open: { ads: 0, elsewhere: 0, career_board: null },
          last_ad: null,
          career_boards: 0,
          awards: [
            {
              publication_number: '90-2026',
              published: day(-5),
              decided: null,
              signed: null,
              buyer: 'Testregionen',
              buyer_number: '2320000001',
              lots: null,
              winners: 2,
              framework: null,
              value: null,
              currency: null,
              source: 'search',
              title: 'Drift av servrar',
              kind: 'award',
              lot_titles: [],
              skills: [],
              url: 'https://ted.europa.eu/en/notice/-/detail/90-2026',
              first_observed: null,
              place: { scope: 'unknown', counties: [] },
              roles: [['data_engineer', 'datalager']],
            },
          ],
          skills: { asked: [], open: {} },
        },
      },
    },
    // The full texts, loaded when an ad is opened.
    'texts-remaining': {
      ...head,
      texts: Object.fromEntries(
        ads.map((a) => [
          a.id,
          {
            description:
              'Vi söker en dataingenjör.\n\nDu har arbetat med dbt.\nMeriterande med Kubernetes.',
            contact_redactions: 0,
          },
        ]),
      ),
    },
    reviews: {
      reviews: {
        '1000': { status: 'applied', note: '', updated_at: head.generated_at },
        '1001': {
          status: 'interesting',
          note: '',
          updated_at: head.generated_at,
        },
      },
    },
  }
}
