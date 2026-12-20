import { test } from 'node:test'
import assert from 'node:assert/strict'
import {
  computeEmployerStackMatch,
  formatPctSigned,
  formatSekCompact,
  normalizeUserStack,
} from '../../src/jobs/employerMatch.ts'

test('employerMatch normalizes user stack aliases and deduplicates', () => {
  assert.deepEqual(
    normalizeUserStack(['python', 'Python', 'k8s', 'postgres']),
    ['Python', 'Kubernetes', 'PostgreSQL'],
  )
})

test('employerMatch computes explainable stack overlap without inflating zero-match employers', () => {
  const match = computeEmployerStackMatch(
    ['Python', 'SQL', 'Azure', 'Databricks', 'React'],
    ['python', 'sql', 'azure', 'dbt', 'Power BI'],
    { openCount: 3, ads12m: 12, junior12m: 2 },
  )
  assert.equal(match.overlapCount, 3)
  assert.equal(match.stackSize, 5)
  assert.ok(Math.abs(match.overlapRatio - 0.6) < 1e-6)
  assert.deepEqual(match.matchedSkills, ['Python', 'SQL', 'Azure'])
  assert.ok(match.score > 0)

  const zero = computeEmployerStackMatch(['Java', 'C#'], ['Python', 'SQL'], {
    openCount: 50,
    ads12m: 200,
  })
  assert.equal(zero.overlapCount, 0)
  assert.equal(zero.score, 0)
})

test('employerMatch formats SEK and signed percentages cleanly without NaN', () => {
  assert.equal(formatSekCompact(null), '—')
  assert.equal(formatSekCompact(50_000_000), '50 MSEK')
  assert.equal(formatSekCompact(1_500_000_000), '1.5 mdr SEK')
  assert.equal(formatPctSigned(null), '—')
  assert.equal(formatPctSigned(0.184), '+18%')
  assert.equal(formatPctSigned(-0.052), '-5%')
})
