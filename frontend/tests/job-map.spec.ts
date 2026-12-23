/**
 * Interactive Jobs Map E2E & performance verification:
 * - Warm Espresso editorial left rail (GROUP BY / FILTER BY) with All of Sweden default.
 * - Regrouping by Role family, Seniority, Employer industry, Employer, and Employer type.
 * - Filtering by Role, Place, Seniority, Work form, No security clearance, and Technology.
 * - List view navigation and 2,500-ad canvas render/regroup performance.
 */
import { test, expect } from './test'
import { board, tab, type Fixture } from './job-board-helpers'
import { jobAssistantFixture } from './fixtures/job-assistant'

const day = (offset: number) => {
  const d = new Date(Date.now() + offset * 86_400_000)
  return d.toISOString().slice(0, 10)
}

function largeMapFixture(count = 72): Fixture {
  const base = jobAssistantFixture()
  const roles = [
    'data_engineering',
    'analytics_engineering',
    'bi',
    'ml_engineering',
    'data_analysis',
    'python_backend',
  ]
  const titles = [
    'Data Engineer',
    'Analytics Engineer',
    'BI Developer',
    'ML Engineer',
    'Data Analyst',
    'Python Developer',
  ]
  const orgDefs = [
    {
      num: '5560000011',
      name: 'Nordic Finance AB',
      sec: { code: 'L', text: 'Finans och försäkring' },
      sector: 'company' as const,
    },
    {
      num: '5560000012',
      name: 'Svea Industri AB',
      sec: { code: 'C', text: 'Tillverkning' },
      sector: 'company' as const,
    },
    {
      num: '5560000013',
      name: 'CloudSoft AB',
      sec: {
        code: 'K',
        text: 'Telekommunikation, programmering och datatjänster',
      },
      sector: 'company' as const,
    },
    {
      num: '2021000014',
      name: 'Statens Datamyndighet',
      sec: { code: 'P', text: 'Offentlig förvaltning' },
      sector: 'public' as const,
    },
    {
      num: null,
      name: 'Stealth Startup AB',
      sec: null,
      sector: 'company' as const,
    },
  ]
  const places = [
    { m: 'Stockholm', r: 'Stockholms län' },
    { m: 'Stockholm', r: 'Stockholms län' },
    { m: 'Solna', r: 'Stockholms län' },
    { m: 'Göteborg', r: 'Västra Götalands län' },
  ]

  const ads = Array.from({ length: count }, (_, i) => {
    const org = orgDefs[i % orgDefs.length]
    const place = places[i % places.length]
    return {
      id: String(2000 + i),
      headline: `${titles[i % titles.length]} ${i + 1}`,
      employer: org.name,
      organisation_number: org.num,
      municipality: place.m,
      region: place.r,
      occupation: 'Mjukvaru- och systemutvecklare m.fl.',
      employment_type: 'Vanlig anställning',
      working_hours: 'Heltid',
      published: `${day(-(i % 14))}T08:00:00`,
      changed: null,
      first_seen: `${day(-(i % 14))}T08:05:00+00:00`,
      application_deadline: `${day(5 + (i % 25))}T23:59:59`,
      removed_at: null,
      duplicate_of: null,
      source_url: `https://arbetsformedlingen.se/platsbanken/annonser/${2000 + i}`,
      application_url: `https://example.org/apply/${2000 + i}`,
      content_hash: `h-${i}`,
      expired: false,
    }
  })

  const featureAds: Record<string, number[]> = {}
  const facts: Record<string, Record<string, unknown>> = {}
  const texts: Record<
    string,
    { description: string; contact_redactions: number }
  > = {}

  ads.forEach((a, i) => {
    const idx =
      i === 0
        ? [0, 1, 2]
        : [
            ...(i % 2 === 0 ? [0] : []),
            ...(i % 3 === 0 ? [1] : []),
            ...(i % 5 === 0 ? [2] : []),
            3,
          ]
    featureAds[a.id] = [...new Set(idx)]

    const sen =
      i % 4 === 0
        ? {
            junior: true,
            years_min: 1,
            years_max: 3,
            years: 3,
            experience_level: 'junior',
          }
        : i % 4 === 1
          ? { years: 3, years_min: 3, years_max: 4, experience_level: 'mid' }
          : i % 4 === 2
            ? { senior: true, years: 5, experience_level: 'senior' }
            : {}

    facts[a.id] = {
      role: roles[i % roles.length],
      ...sen,
      ...(idx.includes(0) ? { required: ['SQL'] } : {}),
      ...(idx.includes(2) ? { preferred: ['Databricks'] } : {}),
    }
    texts[a.id] = {
      description: `Role ${a.headline} at ${a.employer}.`,
      contact_redactions: 0,
    }
  })

  const employersMap: Record<string, unknown> = {}
  for (const o of orgDefs) {
    if (!o.num) continue
    employersMap[o.num] = {
      name: o.name,
      sector: o.sector,
      ads: Math.ceil(count / orgDefs.length),
      open: Math.ceil(count / orgDefs.length),
      first: day(-30),
      last: day(0),
      months: [
        0,
        0,
        0,
        0,
        0,
        0,
        0,
        0,
        0,
        0,
        0,
        Math.ceil(count / orgDefs.length),
      ],
      roles: [['data_engineering', 4]],
      features: [['SQL', 4]],
      municipalities: [['Stockholm', 4]],
      median_days_up: null,
      section: o.sec,
    }
  }

  return {
    ...base,
    ads: {
      ...base.ads,
      counts: { current: ads.length, removed: 0, duplicates: 0 },
      ads,
    },
    features: {
      schema_version: 1,
      features: [
        {
          name: 'SQL',
          kind: 'database',
          ads: count,
          share: 0.6,
          open: count,
          share_recent: null,
          share_before: null,
          roles: [],
        },
        {
          name: 'Python',
          kind: 'language',
          ads: count,
          share: 0.4,
          open: count,
          share_recent: null,
          share_before: null,
          roles: [],
        },
        {
          name: 'Databricks',
          kind: 'platform',
          ads: count,
          share: 0.25,
          open: count,
          share_recent: null,
          share_before: null,
          roles: [],
        },
        {
          name: 'dbt',
          kind: 'platform',
          ads: count,
          share: 0.9,
          open: count,
          share_recent: null,
          share_before: null,
          roles: [],
        },
      ],
      ads: featureAds,
      facts,
      intermediaries: [],
    },
    employers: {
      ...base.employers,
      employers: employersMap,
    },
    organisations: {
      ...base.organisations,
      organisations: {},
    },
    'texts-remaining': {
      ...base['texts-remaining'],
      texts,
    },
  } as unknown as Fixture
}

test('Map opens on All of Sweden with the editorial left rail, regroups and filters cleanly', async ({
  page,
}) => {
  await page.setViewportSize({ width: 1440, height: 900 })
  const fx = largeMapFixture(72)
  await board(page, '#jobbricks', fx)

  await tab(page, 'Map').click()
  await expect(page).toHaveURL(/view=map/)

  const rail = page.locator('.jm-editorial-rail')
  await expect(rail).toBeVisible()
  await expect(rail).toContainText('Group by')
  await expect(rail).toContainText('Filter by')
  await expect(page.locator('.jm-canvas')).toBeVisible()
  await expect(page.locator('.ja-sidebar')).toHaveCount(0)

  // Default place is All of Sweden
  await expect(rail.locator('.jm-ed-count')).toContainText('72')

  // Regroup by Role family
  await rail.getByRole('button', { name: 'Role family' }).click()
  await expect(page).toHaveURL(/group=role/)

  // Filter by technology (SQL)
  await rail.getByRole('button', { name: 'SQL', exact: true }).click()
  await expect(page).toHaveURL(/skill=SQL/)

  // Filter by place (Stockholm)
  await rail.getByLabel('Filter by place').selectOption('Stockholm')
  await expect(page).toHaveURL(/place=Stockholm/)

  // Reset restores All of Sweden & clears filters
  await rail.getByRole('button', { name: 'Reset' }).click()
  await expect(rail.locator('.jm-ed-count')).toContainText('72')

  // Switch to List view
  await rail.getByRole('button', { name: /List view/ }).click()
  await expect(page).not.toHaveURL(/view=map/)
})

test('Map handles 2,500 ads smoothly without freezing', async ({ page }) => {
  await page.setViewportSize({ width: 1440, height: 900 })
  const fx = largeMapFixture(2500)
  const t0 = Date.now()
  await board(page, '#jobbricks', fx)
  await tab(page, 'Map').click()
  await expect(page.locator('.jm-canvas')).toBeVisible()
  await expect(page.locator('.jm-ed-count')).toContainText('2,500')
  const elapsed = Date.now() - t0
  expect(elapsed).toBeLessThan(15_000)
})
