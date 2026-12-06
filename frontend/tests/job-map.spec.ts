/**
 * Interactive Jobs Map collection E2E & performance verification:
 * - Fixture larger than one list page (72 ads > 50/page) with missing industry, missing seniority,
 *   and multi-tech ads (Python + SQL + Databricks).
 * - Full ID parity between List and Map before pagination, regrouping, multi-group selection,
 *   group collapse, any/all & required/preferred tech filters, 0-3 yrs filter, empty state,
 *   drill-down -> AdDetail -> return restoration, keyboard navigation, Swedish/English, mobile,
 *   and 2,500-ad render/regroup performance measurement.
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
      sec: { code: 'K', text: 'Finans och försäkring' },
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
      sec: { code: 'J', text: 'Information och kommunikation' },
      sector: 'company' as const,
    },
    {
      num: '2021000014',
      name: 'Statens Datamyndighet',
      sec: { code: 'O', text: 'Offentlig förvaltning' },
      sector: 'public' as const,
    },
    {
      num: null,
      name: 'Stealth Startup AB',
      sec: null,
      sector: 'company' as const,
    }, // missing industry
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

  // Features: 0=SQL, 1=Python, 2=Databricks, 3=dbt
  const featureAds: Record<string, number[]> = {}
  const facts: Record<string, Record<string, unknown>> = {}
  const texts: Record<
    string,
    { description: string; contact_redactions: number }
  > = {}

  ads.forEach((a, i) => {
    // Ad 0 explicitly has Python + SQL + Databricks; every 2nd ad has SQL; every 3rd has Python.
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

    // Mix junior (0-2), mid (3-4), senior (5+), ranged 1-3, and missing seniority (i % 4 === 3)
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
            : {} // missing seniority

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
      months: [],
      roles: [['data_engineering', 5]],
      features: [['SQL', 5]],
      municipalities: [['Stockholm', 5]],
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

const openFilters = async (page: import('@playwright/test').Page) => {
  const btn = page.locator('.ja-filter-toggle')
  if ((await btn.getAttribute('aria-expanded')) !== 'true') await btn.click()
}

test('list/map ID parity (> 1 list page), Stockholm + SQL, regroup industry -> role family, counts sum to total', async ({
  page,
}) => {
  await page.setViewportSize({ width: 1440, height: 900 })
  const fx = largeMapFixture(140) // > 50/page even after Stockholm + SQL filter
  await board(page, '#jobs', fx)

  await tab(page, 'Ads').click()
  await openFilters(page)
  await page.getByLabel('Place').selectOption('Stockholm')
  await page.locator('.ja-techs').getByRole('button', { name: /^SQL/ }).click()

  // Paginate List completely to gather every canonical filtered List ID.
  while (await page.locator('.ja-more').isVisible()) {
    await page.locator('.ja-more').click()
  }
  const listHrefs = await page
    .locator('a.ja-item')
    .evaluateAll((els) =>
      els.map(
        (el) =>
          new URL((el as HTMLAnchorElement).href).hash.match(/ad=(\d+)/)?.[1] ??
          '',
      ),
    )
  expect(listHrefs.length).toBeGreaterThan(25)
  const listSet = new Set(listHrefs)
  expect(listSet.size).toBe(listHrefs.length)

  // Switch to Map and verify exact ID parity, uniqueness, and group count sum.
  await page
    .locator('.jm-view-switch')
    .getByRole('button', { name: 'Map', exact: true })
    .click()
  await expect(page).toHaveURL(/view=map/)
  await expect(page.locator('.jm-group-card').first()).toBeVisible()

  const mapIds = await page
    .locator('.jm-tile')
    .evaluateAll((els) => els.map((el) => el.getAttribute('data-ad-id') ?? ''))
  expect(mapIds.length).toBe(listHrefs.length)
  expect(new Set(mapIds)).toEqual(listSet)
  // Ad 2000 (Python + SQL + Databricks) appears exactly once
  expect(mapIds.filter((id) => id === '2000')).toHaveLength(1)

  const groupCounts = await page
    .locator('.jm-group-card')
    .evaluateAll((els) =>
      els.map((el) => Number(el.getAttribute('data-group-count'))),
    )
  expect(groupCounts.reduce((a, b) => a + b, 0)).toBe(listHrefs.length)
  // Missing industry group ("Not specified") is present
  await expect(
    page.locator('.jm-group-card[data-group-key="__none__"]'),
  ).toBeVisible()

  // Regroup from Employer industry -> Role family
  await page.getByLabel('Group by').selectOption('role')
  await expect(page).toHaveURL(/group=role/)
  const roleMapIds = await page
    .locator('.jm-tile')
    .evaluateAll((els) => els.map((el) => el.getAttribute('data-ad-id') ?? ''))
  expect(roleMapIds.length).toBe(listHrefs.length)
  expect(new Set(roleMapIds)).toEqual(listSet)

  const roleCounts = await page
    .locator('.jm-group-card')
    .evaluateAll((els) =>
      els.map((el) => Number(el.getAttribute('data-group-count'))),
    )
  expect(roleCounts.reduce((a, b) => a + b, 0)).toBe(listHrefs.length)
})

test('multi-group selection across Map & List, collapse preserves count, any/all tech, empty state, drill-down & return', async ({
  page,
}) => {
  await page.setViewportSize({ width: 1440, height: 900 })
  const fx = largeMapFixture(72)
  await board(page, '#jobs?view=map&place=sverige', fx)

  // Open Show groups, search & select Finance + Manufacturing
  await page.getByRole('button', { name: /Show groups/ }).click()
  await page.getByLabel('Search groups').fill('Finance')
  await page.locator('.jm-picker-item', { hasText: 'Finance' }).click()
  await page.getByLabel('Search groups').fill('Manufacturing')
  await page.locator('.jm-picker-item', { hasText: 'Manufacturing' }).click()
  await page.keyboard.press('Escape')

  await expect(page.locator('.jm-group-card')).toHaveCount(2)
  const mapCount = await page.locator('.jm-tile').count()
  expect(mapCount).toBeGreaterThan(0)

  // Collapse Finance group: body hides, count stays preserved
  const finCard = page.locator('.jm-group-card[data-group-key="K"]')
  const finCountBefore = await finCard.getAttribute('data-group-count')
  await finCard.getByRole('button', { name: 'Collapse' }).focus()
  await page.keyboard.press('Enter')
  await expect(finCard.locator('.jm-group-body')).toHaveCount(0)
  expect(await finCard.getAttribute('data-group-count')).toBe(finCountBefore)
  await finCard.getByRole('button', { name: 'Expand' }).focus()
  await page.keyboard.press('Enter')
  await expect(finCard.locator('.jm-group-body')).toHaveCount(1)

  // Switch to List and confirm same group selection applies consistently
  await page.getByRole('button', { name: 'List', exact: true }).click()
  await expect(page.locator('#ja-list-head')).toContainText(String(mapCount))

  // Back to Map, drill into Finance group -> Reading scale -> open an ad -> return
  await page
    .locator('.jm-view-switch')
    .getByRole('button', { name: 'Map', exact: true })
    .click()
  await finCard.locator('.jm-group-title-btn').focus()
  await page.keyboard.press('Enter')
  await expect(page).toHaveURL(/focus=K/)
  await expect(page.locator('.jm-focus')).toBeVisible()
  const firstCard = page.locator('.jm-card').first()
  await expect(firstCard.locator('.jm-card-title')).toBeVisible()
  await expect(firstCard.locator('.jm-card-employer')).toContainText(
    'Nordic Finance AB',
  )
  await firstCard.click()

  // AdDetail opens with original application link
  await expect(page).toHaveURL(/ad=\d+/)
  await expect(page.locator('#ja-detail-title')).toBeVisible()
  await expect(page.locator('.ja-apply')).toHaveAttribute(
    'href',
    /example\.org\/apply\//,
  )

  // Return restores Map, focus=K, and selected groups
  await page.getByRole('button', { name: /Back to group/ }).click()
  await expect(page).not.toHaveURL(/ad=/)
  await expect(page).toHaveURL(/view=map/)
  await expect(page).toHaveURL(/focus=K/)
  await expect(page.locator('.jm-focus')).toBeVisible()

  // Clear groups & test Match any vs Match all + 0-3 yrs + empty state
  await page.getByRole('button', { name: 'Show all groups' }).click()
  await openFilters(page)
  await page.locator('.ja-techs').getByRole('button', { name: /^SQL/ }).click()
  await page
    .locator('.ja-techs')
    .getByRole('button', { name: /^Python/ })
    .click()
  const allCount = Number(
    await page.locator('.jm-root').getAttribute('data-total-ads'),
  )
  await page.getByRole('button', { name: 'Match any' }).click()
  const anyCount = Number(
    await page.locator('.jm-root').getAttribute('data-total-ads'),
  )
  expect(anyCount).toBeGreaterThan(allCount)

  // Required vs Preferred distinction & empty state when no ads match
  await page.getByRole('button', { name: 'Match all' }).click()
  await page.getByLabel('Quick experience filter').selectOption('up_to_3')
  const upTo3Count = Number(
    await page.locator('.jm-root').getAttribute('data-total-ads'),
  )
  expect(upTo3Count).toBeGreaterThan(0)
  await page.getByRole('button', { name: 'Required', exact: true }).click()
  await page.getByRole('button', { name: 'Preferred', exact: true }).click()
  await expect(page.locator('.jm-empty')).toBeVisible()
})

test('keyboard navigation, Swedish language toggle, and mobile group-index flow', async ({
  page,
}) => {
  // Desktop Swedish check
  await page.setViewportSize({ width: 1280, height: 800 })
  const fx = largeMapFixture(40)
  await board(page, '#jobs?view=map&place=sverige', fx)

  // Keyboard: open Show groups with Enter, close with Escape
  const pickerBtn = page.getByRole('button', { name: /Show groups/ })
  await pickerBtn.focus()
  await page.keyboard.press('Enter')
  await expect(page.locator('#jm-group-picker-panel')).toBeVisible()
  await page.keyboard.press('Escape')
  await expect(page.locator('#jm-group-picker-panel')).toHaveCount(0)

  // Toggle to Swedish
  await page.getByRole('button', { name: /SV|Svenska/i }).click()
  await expect(
    page
      .locator('.jm-view-switch')
      .getByRole('button', { name: 'Karta', exact: true }),
  ).toBeVisible()
  await expect(page.getByLabel('Gruppera efter')).toBeVisible()

  // Mobile layout: starts with group names and counts, no horizontal overflow, opens cards on tap
  await page.setViewportSize({ width: 390, height: 844 })
  await expect(page.locator('.jm-mobile-index')).toBeVisible()
  const overflow = await page.evaluate(
    () => document.documentElement.scrollWidth > window.innerWidth,
  )
  expect(overflow).toBe(false)
  await page.locator('.jm-mobile-group-btn').first().click()
  await expect(page.locator('.jm-focus')).toBeVisible()
  await expect(page.locator('.jm-card').first()).toBeVisible()
})

test('performance: measure initial Map render and regrouping on 2,500 ads', async ({
  page,
}) => {
  await page.setViewportSize({ width: 1440, height: 900 })
  const adCount = 2500
  const fx = largeMapFixture(adCount)

  const t0 = Date.now()
  await board(page, '#jobs?view=map&place=sverige', fx)
  await expect(page.locator('.jm-group-card').first()).toBeVisible()
  const initialRenderMs = Date.now() - t0

  expect(await page.locator('.jm-root').getAttribute('data-total-ads')).toBe(
    String(adCount),
  )

  const t1 = Date.now()
  await page.getByLabel('Group by').selectOption('role')
  await expect(page.locator('.jm-group-card').first()).toBeVisible()
  const regroupRoleMs = Date.now() - t1

  const t2 = Date.now()
  await page.getByLabel('Group by').selectOption('employer_type')
  await expect(page.locator('.jm-group-card').first()).toBeVisible()
  const regroupTypeMs = Date.now() - t2

  console.log(
    `[PERF] ads=${adCount} initialMapRender=${initialRenderMs}ms regroupToRole=${regroupRoleMs}ms regroupToEmployerType=${regroupTypeMs}ms`,
  )
  expect(initialRenderMs).toBeLessThan(10_000)
  expect(regroupRoleMs).toBeLessThan(5_000)
  expect(regroupTypeMs).toBeLessThan(5_000)
})
