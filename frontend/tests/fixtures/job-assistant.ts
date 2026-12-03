/**
 * Synthetic job-search files for the #jobs spec: invented ads, their technologies and texts in
 * the shape of platform/gold/job_assistant/export.py and features.py, dated relative to the test run.
 * Never published.
 */
const day = (offset: number) => {
  const d = new Date(Date.now() + offset * 86_400_000)
  return d.toISOString().slice(0, 10)
}
const PLACES = ['Stockholm', 'Solna', 'Göteborg', 'Malmö']
const TITLES = [
  'Data Engineer',
  'Analytics Engineer',
  'Python-utvecklare',
  'BI-utvecklare',
  'ML Engineer',
  'Dataanalytiker',
]

export function jobAssistantFixture() {
  const ads = Array.from({ length: 30 }, (_, i) => ({
    id: String(1000 + i),
    headline: `${TITLES[i % TITLES.length]} ${i + 1}`,
    employer: `Testbolag ${String.fromCharCode(65 + (i % 6))} AB`,
    organisation_number: null,
    municipality: PLACES[i % PLACES.length],
    region: 'Testlän',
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
    features: ['dbt', 'Kubernetes', 'SQL'].map((name) => ({
      name,
      kind: 'tool',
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
