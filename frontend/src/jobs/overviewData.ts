/**
 * What the Overview shows, worked out from the files the map already loads. Pure, for the unit
 * tests. Nothing here is a forecast: a contract and a job are related only by the supplier's
 * organisation number and a technology that both name.
 */
import type { CvProfile } from './cvParser.ts'
import { scoreCvMatch, type CvMatchResult } from './cvMatch.ts'
import {
  expTone,
  type Award,
  type Employer,
  type Employers,
  type ExpTone,
  type Feature,
  type Organisation,
  type Organisations,
  type Row,
} from './model.ts'
import { inProfile } from './scope.ts'

/** A brick's colour: a seniority or a source. */
export type Fill = ExpTone | 'board' | 'both' | 'outside'
export type Tower = {
  key: string
  label: string
  count: number
  parts: [Fill, number][]
}

export const TONE_ORDER: ExpTone[] = [
  'junior',
  'mid',
  'senior',
  'student',
  'none',
]

export function tonesOf(rows: Row[]) {
  const out: Record<ExpTone, number> = {
    junior: 0,
    mid: 0,
    senior: 0,
    student: 0,
    none: 0,
  }
  for (const r of rows) out[expTone(r.facts)]++
  return out
}

/** How many jobs one brick stands for, so the wall never has more than `cap` bricks. */
export const perBrick = (total: number, cap: number) =>
  [1, 2, 5, 10, 20, 50, 100].find((n) => total / n <= cap) ?? 200

/** The bricks of each part. A part that has any jobs keeps at least one brick. */
export const bricksOf = (tower: Tower, per: number): [Fill, number][] =>
  tower.parts.map(([fill, n]) => [
    fill,
    n > 0 ? Math.max(1, Math.round(n / per)) : 0,
  ])

/** Largest groups at the edges and the smallest in the middle, which leaves room for the title. */
export function valley<T>(sorted: T[]): T[] {
  const left: T[] = []
  const right: T[] = []
  sorted.forEach((item, i) => (i % 2 ? right.unshift(item) : left.push(item)))
  return [...left, ...right]
}

/**
 * Where the jobs were found. `jobs` are unique vacancies, whose merged ads are in `sources`;
 * `ads` is how many ads they were before merging.
 */
export function sourceSplit(jobs: Row[]) {
  const out = { ads: 0, boardAds: 0, board: 0, both: 0, outside: 0 }
  for (const { sources = [] } of jobs) {
    const board = sources.filter((s) => s.source === 'platsbanken').length
    out.ads += Math.max(1, sources.length)
    out.boardAds += board
    if (!board) out.outside++
    else if (board < sources.length) out.both++
    else out.board++
  }
  return out
}

/** Distinct award notices held, and the year of the first. A notice can have several winners. */
export function awardCount(orgs: Organisations | null) {
  const notices = new Set<string>()
  let first = ''
  for (const o of Object.values(orgs?.organisations ?? {}))
    for (const a of o.awards ?? []) {
      notices.add(a.publication_number)
      if (!first || a.published < first) first = a.published
    }
  return { notices: notices.size, since: first.slice(0, 4) }
}

function byEmployer(jobs: Row[]) {
  const out = new Map<string, Row[]>()
  for (const r of jobs) {
    const org = r.ad.organisation_number
    if (!org) continue
    const known = out.get(org)
    if (known) known.push(r)
    else out.set(org, [r])
  }
  return out
}

export type ContractExample = {
  org: string
  supplier: Organisation
  award: Award
  /** What the notice and the supplier's open jobs both name. */
  shared: string[]
  /** The supplier's open jobs that name it. */
  jobs: Row[]
}

/**
 * The newest contract of each supplier that has open jobs naming a technology of that contract.
 * Suppliers with one such job come last. Common ways of working (agile, GDPR) are left out: they
 * relate almost any contract to almost any job.
 */
export function contractExamples(
  jobs: Row[],
  orgs: Organisations | null,
  catalogue: Feature[],
  limit = 3,
): ContractExample[] {
  if (!orgs) return []
  const concrete = new Set(
    catalogue
      .filter((f) => f.kind !== 'practice' || f.share < 0.05)
      .map((f) => f.name),
  )
  const out: ContractExample[] = []
  for (const [org, open] of byEmployer(jobs)) {
    const supplier = orgs.organisations[org]
    const newest = [...(supplier?.awards ?? [])].sort(
      (a, b) =>
        b.published.localeCompare(a.published) ||
        b.publication_number.localeCompare(a.publication_number),
    )
    for (const award of newest) {
      if (!award.title) continue
      const named = new Set(
        (award.skills ?? []).map((s) => s.skill).filter((s) => concrete.has(s)),
      )
      const related = open.filter((r) => r.features?.some((f) => named.has(f)))
      if (!related.length) continue
      const shared = [...named].filter((s) =>
        related.some((r) => r.features!.includes(s)),
      )
      out.push({ org, supplier, award, shared, jobs: related })
      break
    }
  }
  return out
    .sort(
      (a, b) =>
        Number(b.jobs.length > 1) - Number(a.jobs.length > 1) ||
        b.award.published.localeCompare(a.award.published) ||
        a.org.localeCompare(b.org),
    )
    .slice(0, limit)
}

export type EmployerExample = {
  org: string
  name: string
  employer: Employer
  jobs: Row[]
}

/**
 * The employer with most open jobs in each industry, without the firms known to hire for their
 * clients (staffing and consultancies) and without SNI section O, where most staffing is.
 */
export function topEmployers(
  jobs: Row[],
  employers: Employers | null,
  limit = 6,
): EmployerExample[] {
  if (!employers) return []
  const industries = new Set<string>()
  return [...byEmployer(jobs.filter((r) => !r.intermediary))]
    .filter(([org]) => {
      const e = employers.employers[org]
      return e?.section && e.section.code !== 'O' && !e.intermediary
    })
    .sort((a, b) => b[1].length - a[1].length || a[0].localeCompare(b[0]))
    .filter(([org]) => {
      const { code } = employers.employers[org].section!
      return !industries.has(code) && industries.add(code)
    })
    .slice(0, limit)
    .map(([org, rows]) => ({
      org,
      name: employers.employers[org].name,
      employer: employers.employers[org],
      jobs: rows,
    }))
}

/** Made up, and labelled so on the page. */
export const EXAMPLE_PROFILE: CvProfile = {
  skills: ['Python', 'SQL', 'Git', 'Azure', 'Docker'],
  roles: ['data_engineer'],
  experience_level: 'mid',
  preferred_locations: ['Stockholm'],
  work_mode: '',
}

/** A job in the profile's roles with some requirements met and some missing, the same every time. */
export function matchExample(
  jobs: Row[],
  profile: CvProfile,
): { row: Row; result: CvMatchResult } | null {
  let best: { row: Row; result: CvMatchResult } | null = null
  for (const row of jobs) {
    const needs = row.required?.length ?? 0
    if (needs < 3 || needs > 8 || !row.ad.municipality) continue
    if (
      profile.roles.length &&
      !profile.roles.some((r) => inProfile(row.facts?.role, r))
    )
      continue
    const result = scoreCvMatch(row, profile)
    if (!result.missingRequired.length || result.matchedRequired.length < 2)
      continue
    const more = result.score - (best?.result.score ?? 0)
    if (!best || more > 0 || (more === 0 && row.ad.id < best.row.ad.id))
      best = { row, result }
  }
  return best
}
