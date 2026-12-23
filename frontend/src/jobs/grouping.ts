/**
 * Grouping logic for the Jobs List and Map views: classifies every canonical ad into a main group
 * and an optional subgroup using existing delivered fields (employers.json SNI 2025 section,
 * features.json role & seniority facts, intermediary/sector employer type, and employer name).
 * Pure, so unit tests run it without a browser.
 */
import { l } from '../i18n.ts'
import {
  CLASSES,
  expTone,
  type Employers,
  type ExpTone,
  type Organisations,
  type Row,
} from './model.ts'
import { NO_ROLE, roleKeyOf, roleName } from './roles.ts'
import { profileOf } from './scope.ts'
import { stackFit } from './stack.ts'

export const GROUP_DIMS = [
  'industry',
  'role',
  'seniority',
  'contract',
  'employer_type',
  'employer',
  'place',
  'match',
] as const
export type GroupDim = (typeof GROUP_DIMS)[number]

export const GROUP_SORTS = ['size', 'name'] as const
export type GroupSort = (typeof GROUP_SORTS)[number]

export const MISSING_GROUP = NO_ROLE

export const DEFAULT_GROUP: GroupDim = 'industry'
export const DEFAULT_SUBGROUP: GroupDim | 'none' = 'seniority'

export const GROUP_DIM_LABELS: Record<GroupDim, [string, string]> = {
  industry: ['Employer industry', 'Arbetsgivarens bransch'],
  role: ['Role family', 'Rollfamilj'],
  seniority: ['Seniority', 'Erfarenhetsnivå'],
  contract: ['Public contract', 'Offentligt kontrakt'],
  employer_type: ['Employer type', 'Arbetsgivartyp'],
  employer: ['Employer', 'Arbetsgivare'],
  place: ['Location', 'Ort'],
  match: ['Match level', 'Matchning'],
}

const MATCH_LABELS: Record<string, [string, string]> = {
  strong: ['Strong match', 'Stark matchning'],
  possible: ['Possible match', 'Möjlig matchning'],
  stretch: ['Some overlap', 'Viss överlappning'],
  outside: ['No overlap', 'Ingen överlappning'],
  [MISSING_GROUP]: ['No technology named', 'Ingen teknik angiven'],
}

/**
 * SNI 2025 sections in [English, Swedish], the version register.py reads. From J the letters differ
 * from SNI 2007: IT consultancies are K here, where SNI 2007 had finance.
 */
export const SNI_SECTIONS: Record<string, [string, string]> = {
  A: ['Agriculture & forestry', 'Jordbruk och skogsbruk'],
  B: ['Mining & quarrying', 'Utvinning av mineral'],
  C: ['Manufacturing & industry', 'Tillverkning och industri'],
  D: ['Energy & utilities', 'El, gas och värme'],
  E: ['Water & waste', 'Vatten och avfall'],
  F: ['Construction', 'Byggverksamhet'],
  G: ['Retail & trade', 'Handel'],
  H: ['Transport & logistics', 'Transport och magasinering'],
  I: ['Hospitality', 'Hotell och restaurang'],
  J: ['Publishing & media', 'Förlag och medier'],
  K: ['IT & telecommunications', 'IT och telekom'],
  L: ['Finance & insurance', 'Finans och försäkring'],
  M: ['Real estate', 'Fastighetsverksamhet'],
  N: ['Professional & scientific', 'Juridik, ekonomi, vetenskap och teknik'],
  O: ['Administrative & staffing', 'Uthyrning, bemanning och stödtjänster'],
  P: ['Public administration & defence', 'Offentlig förvaltning och försvar'],
  Q: ['Education', 'Utbildning'],
  R: ['Health & social care', 'Vård och omsorg'],
  S: ['Arts & entertainment', 'Kultur, idrott och fritid'],
  T: ['Other services', 'Annan serviceverksamhet'],
  U: ['Household activities', 'Förvärvsarbete i hushåll'],
  V: ['International organisations', 'Internationella organisationer'],
}

const SENIORITY_LABELS: Record<ExpTone, [string, string]> = {
  junior: ['Junior (0–2 yrs)', 'Junior (0–2 år)'],
  mid: ['Mid (2–4 yrs)', 'Mellannivå (2–4 år)'],
  senior: ['Senior (5+ yrs)', 'Senior (5+ år)'],
  student: ['Student', 'Student'],
  none: ['Not specified', 'Ej angivet'],
}

const SENIORITY_ORDER: Record<string, number> = {
  junior: 0,
  mid: 1,
  [MISSING_GROUP]: 2,
  none: 2,
  senior: 3,
  student: 4,
}

const bySeniority = (a: Row, b: Row) =>
  (SENIORITY_ORDER[expTone(a.facts)] ?? 9) -
  (SENIORITY_ORDER[expTone(b.facts)] ?? 9)

const EMPLOYER_TYPE_LABELS: Record<string, [string, string]> = {
  intermediary: ['Consultancy / staffing', 'Konsult / bemanning'],
  public: ['Public sector', 'Offentlig sektor'],
  company: ['Private company', 'Aktiebolag'],
  other_org: ['Other organisation', 'Annan organisation'],
  [MISSING_GROUP]: ['Not specified', 'Ej angivet'],
}

export const notSpecifiedLabel = () => l('Not specified', 'Ej angivet')

export function resolveGroupDim(value?: string): GroupDim {
  return value && (GROUP_DIMS as readonly string[]).includes(value)
    ? (value as GroupDim)
    : DEFAULT_GROUP
}

/** Resolves the subgroup dimension and guarantees it never matches the main group dimension. */
export function resolveSubgroupDim(
  value: string | undefined,
  main: GroupDim,
): GroupDim | 'none' {
  if (value === 'none') return 'none'
  if (value && (GROUP_DIMS as readonly string[]).includes(value)) {
    return value === main ? 'none' : (value as GroupDim)
  }
  return DEFAULT_SUBGROUP === main ? 'none' : DEFAULT_SUBGROUP
}

export function resolveGroupSort(value?: string): GroupSort {
  return value === 'name' ? 'name' : 'size'
}

export function selectedGroupsOf(value: string): string[] {
  return value
    .split(',')
    .map((s) => s.trim())
    .filter(Boolean)
}

/** Classifies a single canonical ad row into { key, label } for the requested dimension. */
export function classifyRow(
  row: Row,
  dim: GroupDim,
  employers?: Employers | null,
  orgs?: Organisations | null,
  stack: string[] = [],
): { key: string; label: string } {
  const orgNum = row.ad.organisation_number ?? ''
  const emp = orgNum ? employers?.employers[orgNum] : undefined
  const org = orgNum ? orgs?.organisations[orgNum] : undefined

  if (dim === 'industry') {
    const sec = emp?.section
    if (!sec?.code) return { key: MISSING_GROUP, label: notSpecifiedLabel() }
    const code = sec.code.trim().toUpperCase()
    const mapped = SNI_SECTIONS[code]
    const text = mapped ? l(...mapped) : sec.text || code
    return { key: code, label: text }
  }

  if (dim === 'seniority') {
    const tone = expTone(row.facts)
    if (tone === 'none')
      return { key: MISSING_GROUP, label: notSpecifiedLabel() }
    return { key: tone, label: l(...SENIORITY_LABELS[tone]) }
  }

  if (dim === 'role') {
    const key = roleKeyOf(row)
    return { key, label: roleName(key) }
  }

  if (dim === 'place') {
    const key = row.ad.municipality ?? row.ad.region
    return key
      ? { key, label: key }
      : { key: MISSING_GROUP, label: notSpecifiedLabel() }
  }

  if (dim === 'match') {
    const key = stackFit(row, stack)?.class ?? MISSING_GROUP
    return { key, label: l(...MATCH_LABELS[key]) }
  }

  if (dim === 'contract') {
    const awards = org?.awards ?? []
    if (!awards.length) {
      return {
        key: MISSING_GROUP,
        label: l('No public contract', 'Inget offentligt kontrakt'),
      }
    }
    const rowSkills = new Set(row.features ?? [])
    const rowRole = row.facts?.role ? profileOf(row.facts.role) : ''
    const best =
      awards.find(
        (a) =>
          (rowRole && (a.roles ?? []).some(([r]) => r === rowRole)) ||
          (a.skills ?? []).some((s) => rowSkills.has(s.skill)),
      ) ?? awards[0]
    const rawTitle = (
      best.title ||
      best.buyer ||
      best.publication_number
    ).trim()
    const shortTitle =
      rawTitle.length > 42 ? `${rawTitle.slice(0, 40).trimEnd()}…` : rawTitle
    const winner = org?.name ?? row.ad.employer
    return {
      key: `${best.publication_number}::${orgNum}`,
      label: winner ? `${shortTitle} (${winner})` : shortTitle,
    }
  }

  if (dim === 'employer_type') {
    const isIntermediary = Boolean(
      row.intermediary || org?.intermediary || emp?.intermediary,
    )
    if (isIntermediary)
      return {
        key: 'intermediary',
        label: l(...EMPLOYER_TYPE_LABELS.intermediary),
      }
    const sector = org?.sector ?? emp?.sector
    if (!sector) return { key: MISSING_GROUP, label: notSpecifiedLabel() }
    if (sector === 'public')
      return { key: 'public', label: l(...EMPLOYER_TYPE_LABELS.public) }
    if (sector === 'company')
      return { key: 'company', label: l(...EMPLOYER_TYPE_LABELS.company) }
    return { key: 'other_org', label: l(...EMPLOYER_TYPE_LABELS.other_org) }
  }

  // employer
  const name = (org?.name ?? row.ad.employer ?? '').trim()
  if (!name) return { key: MISSING_GROUP, label: notSpecifiedLabel() }
  const key = orgNum || `name:${name.toLocaleLowerCase('sv')}`
  return { key, label: name }
}

/** Filters rows to only those belonging to any of the selected group keys (empty = all). */
export function filterByGroups(
  rows: Row[],
  dim: GroupDim,
  selectedKeys: string[],
  employers?: Employers | null,
  orgs?: Organisations | null,
  stack?: string[],
): Row[] {
  if (!selectedKeys.length) return rows
  const allowed = new Set(selectedKeys)
  return rows.filter((r) =>
    allowed.has(classifyRow(r, dim, employers, orgs, stack).key),
  )
}

export type GroupOption = {
  key: string
  label: string
  count: number
}

export type AdSubgroup = {
  key: string
  label: string
  count: number
  rows: Row[]
}

export type AdGroup = {
  key: string
  label: string
  count: number
  rows: Row[]
  subgroups: AdSubgroup[]
  tones: Record<ExpTone, number>
}

function compareBuckets(
  a: { key: string; label: string; count: number },
  b: { key: string; label: string; count: number },
  dim: GroupDim,
  sort: GroupSort,
): number {
  const aMiss = a.key === MISSING_GROUP ? 1 : 0
  const bMiss = b.key === MISSING_GROUP ? 1 : 0
  if (dim === 'match') {
    const at = (k: string) => (CLASSES as string[]).indexOf(k) + 1 || 9
    return at(a.key) - at(b.key)
  }
  if (sort === 'name') {
    if (aMiss !== bMiss) return aMiss - bMiss
    return a.label.localeCompare(b.label, 'sv')
  }
  // Seniority subgroups look most natural in Junior -> Mid -> Senior -> Not specified order when tied or used as subgroup.
  if (dim === 'seniority' && sort === 'size') {
    return (
      b.count - a.count ||
      (SENIORITY_ORDER[a.key] ?? 9) - (SENIORITY_ORDER[b.key] ?? 9)
    )
  }
  return (
    b.count - a.count || aMiss - bMiss || a.label.localeCompare(b.label, 'sv')
  )
}

/** Computes all available group options and their counts from the complete filtered result set. */
export function listGroupOptions(
  rows: Row[],
  dim: GroupDim,
  sort: GroupSort,
  employers?: Employers | null,
  orgs?: Organisations | null,
  stack?: string[],
): GroupOption[] {
  const map = new Map<string, GroupOption>()
  for (const r of rows) {
    const { key, label } = classifyRow(r, dim, employers, orgs, stack)
    const hit = map.get(key)
    if (hit) hit.count += 1
    else map.set(key, { key, label, count: 1 })
  }
  return [...map.values()].sort((a, b) => compareBuckets(a, b, dim, sort))
}

/** Builds main groups and optional subgroups from the complete filtered result set. */
export function buildGroups(
  rows: Row[],
  dim: GroupDim,
  sub: GroupDim | 'none',
  sort: GroupSort,
  employers?: Employers | null,
  orgs?: Organisations | null,
  stack?: string[],
): AdGroup[] {
  const effectiveSub = sub === dim ? 'none' : sub
  const map = new Map<string, AdGroup>()

  for (const r of rows) {
    const { key, label } = classifyRow(r, dim, employers, orgs, stack)
    let group = map.get(key)
    if (!group) {
      group = {
        key,
        label,
        count: 0,
        rows: [],
        subgroups: [],
        tones: { junior: 0, mid: 0, senior: 0, student: 0, none: 0 },
      }
      map.set(key, group)
    }
    group.count += 1
    group.rows.push(r)
    group.tones[expTone(r.facts)] += 1
  }

  const out = [...map.values()].sort((a, b) => compareBuckets(a, b, dim, sort))
  for (const group of out) group.rows.sort(bySeniority)

  if (effectiveSub !== 'none') {
    for (const group of out) {
      const subMap = new Map<string, AdSubgroup>()
      for (const r of group.rows) {
        const { key, label } = classifyRow(r, effectiveSub, employers, orgs)
        let sg = subMap.get(key)
        if (!sg) {
          sg = { key, label, count: 0, rows: [] }
          subMap.set(key, sg)
        }
        sg.count += 1
        sg.rows.push(r)
      }
      group.subgroups = [...subMap.values()].sort((a, b) => {
        if (effectiveSub === 'seniority') {
          return (SENIORITY_ORDER[a.key] ?? 9) - (SENIORITY_ORDER[b.key] ?? 9)
        }
        return compareBuckets(a, b, effectiveSub, 'size')
      })
      for (const sg of group.subgroups) sg.rows.sort(bySeniority)
    }
  }

  return out
}

const TONES: ExpTone[] = ['junior', 'mid', 'senior', 'student', 'none']

/**
 * The bricks of a group's miniature wall: one per ad up to `cap`, above that a proportional
 * sample (largest remainder) in which every seniority the group has keeps at least one brick.
 */
export function miniBricks(tones: Record<ExpTone, number>, cap: number) {
  const total = TONES.reduce((sum, t) => sum + tones[t], 0)
  if (total <= cap) return { ...tones }
  const exact = TONES.map((t) => (tones[t] / total) * cap)
  const out = exact.map((n) => (n > 0 ? Math.max(1, Math.floor(n)) : 0))
  let left = cap - out.reduce((sum, n) => sum + n, 0)
  while (left !== 0) {
    const step = Math.sign(left)
    let best = -1
    for (let i = 0; i < out.length; i++) {
      if (!exact[i] || (step < 0 && out[i] < 2)) continue
      if (
        best < 0 ||
        step * (exact[i] - out[i]) > step * (exact[best] - out[best])
      )
        best = i
    }
    out[best] += step
    left -= step
  }
  return Object.fromEntries(TONES.map((t, i) => [t, out[i]])) as Record<
    ExpTone,
    number
  >
}

/**
 * The masonry of a miniature wall as one path per seniority, in a space where a brick is 18 wide,
 * 6 high and 2 apart. A group that fits has one brick per ad. A larger one fills every row with
 * shares: odd rows then start and end with half a brick, so both edges stay straight.
 */
export function brickWall(
  tones: Record<ExpTone, number>,
  columns: number,
  rows: number,
) {
  const total = TONES.reduce((sum, t) => sum + tones[t], 0)
  const exact = total <= columns * rows - Math.floor(rows / 2)
  const units = exact ? tones : miniBricks(tones, columns * rows)
  const paths = { junior: '', mid: '', senior: '', student: '', none: '' }
  const lay = (tone: ExpTone, x: number, line: number, width = 18) => {
    paths[tone] += `M${x} ${line * 8}h${width}v6h-${width}z`
  }
  let line = 0
  let at = 0
  for (const tone of TONES)
    for (let i = 0; i < units[tone]; i++) {
      const odd = line % 2
      if (exact) lay(tone, at * 20 + odd * 10, line)
      else if (!odd) lay(tone, at * 20, line)
      else {
        lay(tone, at ? at * 20 - 10 : 0, line, at ? 18 : 8)
        if (at === columns - 1) lay(tone, at * 20 + 10, line, 8)
      }
      if (++at === columns - (exact ? odd : 0)) {
        at = 0
        line++
      }
    }
  return { exact, paths, width: columns * 20 - 2, lines: line + (at ? 1 : 0) }
}
