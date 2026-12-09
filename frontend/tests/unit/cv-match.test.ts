/**
 * Unit tests for client-side CV parsing (cvParser.ts) and explainable CV matching (cvMatch.ts).
 */
import { test } from 'node:test'
import assert from 'node:assert/strict'
import { parseCvText } from '../../src/jobs/cvParser.ts'
import { scoreCvMatch } from '../../src/jobs/cvMatch.ts'
import type { Row } from '../../src/jobs/model.ts'

function sampleRow(overrides: Partial<Row> = {}): Row {
  return {
    ad: {
      id: 'ad-1',
      headline: 'Data Engineer',
      employer: 'Nordvik Energi AB',
      municipality: 'Stockholm',
      region: 'Stockholms län',
      first_seen: '2026-12-01T10:00:00',
      published: '2026-12-01T10:00:00',
    } as unknown as Row['ad'],
    features: ['Python', 'SQL', 'dbt', 'Databricks', 'Docker'],
    required: ['Python', 'SQL', 'dbt'],
    preferred: ['Databricks', 'Docker'],
    facts: {
      role: 'data_engineering',
      years_min: 1,
      years_max: 3,
      experience_level: 'junior',
      work_mode: 'hybrid',
      required: ['Python', 'SQL', 'dbt'],
      preferred: ['Databricks', 'Docker'],
    },
    ...overrides,
  }
}

test('parseCvText deterministically extracts canonical skills, roles, seniority, cities and work mode', () => {
  const text = `
    Anton Ernstsson — Data Engineer (Stockholm, hybrid)
    2 års erfarenhet av Python, SQL, PySpark, Azure Databricks, dbt och DuckDB.
    Bygger datapipelines med GitHub Actions och Playwright.
  `
  const profile = parseCvText(text)
  assert.ok(profile.skills.includes('Python'))
  assert.ok(profile.skills.includes('SQL'))
  assert.ok(profile.skills.includes('PySpark'))
  assert.ok(profile.skills.includes('Azure'))
  assert.ok(profile.skills.includes('Databricks'))
  assert.ok(profile.skills.includes('dbt'))
  assert.ok(profile.skills.includes('DuckDB'))
  assert.ok(profile.roles.includes('data_engineer'))
  assert.equal(profile.experience_level, 'junior')
  assert.equal(profile.work_mode, 'hybrid')
  assert.ok(profile.preferred_locations.includes('Stockholm'))
})

test('scoreCvMatch weights required skills higher than preferred and reports missingRequired clearly', () => {
  const ad = sampleRow()

  // Candidate A has all 3 required skills + 1 preferred
  const strong = scoreCvMatch(ad, {
    skills: ['Python', 'SQL', 'dbt', 'Databricks'],
    roles: ['data_engineer'],
    experience_level: 'junior',
    preferred_locations: ['Stockholm'],
    work_mode: 'hybrid',
  })
  assert.ok(strong.score >= 85, `expected strong >= 85, got ${strong.score}`)
  assert.deepEqual(strong.matchedRequired, ['Python', 'SQL', 'dbt'])
  assert.deepEqual(strong.matchedPreferred, ['Databricks'])
  assert.deepEqual(strong.missingRequired, [])

  // Candidate B has only preferred skills, missing all 3 required skills
  const weak = scoreCvMatch(ad, {
    skills: ['Databricks', 'Docker'],
    roles: ['data_engineer'],
    experience_level: 'junior',
    preferred_locations: ['Stockholm'],
    work_mode: 'hybrid',
  })
  assert.ok(
    strong.score > weak.score + 30,
    `required skills must outweigh preferred: strong=${strong.score}, weak=${weak.score}`,
  )
  assert.deepEqual(weak.matchedRequired, [])
  assert.deepEqual(weak.matchedPreferred, ['Databricks', 'Docker'])
  assert.deepEqual(weak.missingRequired, ['Python', 'SQL', 'dbt'])
})
