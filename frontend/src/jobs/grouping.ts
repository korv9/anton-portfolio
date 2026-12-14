/**
 * Grouping logic for the Jobs List and Map views: classifies every canonical ad into a main group
 * and an optional subgroup using existing delivered fields (employers.json SNI 2025 section,
 * features.json role & seniority facts, intermediary/sector employer type, and employer name).
 * Pure, so unit tests run it without a browser.
 */
import { l } from '../i18n.ts'
import {
  expTone,
  ROLE_NAMES,
  type Employers,
  type ExpTone,
  type Organisations,
  type Row,
} from './model.ts'
import { PROFILES, profileOf } from './scope.ts'

export const GROUP_DIMS = [
  'industry',
  'role',
  'seniority',
  'contract',
  'employer_type',
  'employer',
] as const
export type GroupDim = (typeof GROUP_DIMS)[number]

export const GROUP_SORTS = ['size', 'name'] as const
export type GroupSort = (typeof GROUP_SORTS)[number]

export const MISSING_GROUP = '__none__'

export const DEFAULT_GROUP: GroupDim = 'industry'
export const DEFAULT_SUBGROUP: GroupDim | 'none' = 'seniority'

export const GROUP_DIM_LABELS: Record<GroupDim, [string, string]> = {
  industry: ['Employer industry', 'Arbetsgivarens bransch'],
  role: ['Role family', 'Rollfamilj'],
  seniority: ['Seniority', 'Erfarenhetsnivå'],
  contract: ['Public contract', 'Offentligt kontrakt'],
  employer_type: ['Employer type', 'Arbetsgivartyp'],
  employer: ['Employer', 'Arbetsgivare'],
}

/** Standard SNI 2025 section labels in [English, Swedish]; falls back to SCB register text. */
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
  J: ['Information & communication', 'Information och kommunikation'],
  K: ['Finance & insurance', 'Finans och försäkring'],
  L: ['Real estate', 'Fastighetsverksamhet'],
  M: ['Professional & scientific', 'Juridik, ekonomi, vetenskap och teknik'],
  N: ['Administrative & staffing', 'Uthyrning och bemanning'],
  O: ['Public administration & defence', 'Offentlig förvaltning och försvar'],
  P: ['Education', 'Utbildning'],
  Q: ['Health & social care', 'Vård och omsorg'],
  R: ['Arts & entertainment', 'Kultur, nöje och fritid'],
  S: ['Other services', 'Annan serviceverksamhet'],
  T: ['Household activities', 'Förvärvsarbete i hushåll'],
  U: ['International organisations', 'Internationella organisationer'],
  V: ['Telecommunications & IT', 'Telekom och IT'],
}

const SENIORITY_LABELS: Record<ExpTone, [string, string]> = {
  junior: ['Junior (0–2 yrs)', 'Junior (0–2 år)'],
  mid: ['Mid (3–4 yrs)', 'Mellannivå (3–4 år)'],
  senior: ['Senior (5+ yrs)', 'Senior (5+ år)'],
  none: ['Not specified', 'Ej angivet'],
}

const SENIORITY_ORDER: Record<string, number> = {
  junior: 0,
  mid: 1,
  [MISSING_GROUP]: 2,
  none: 2,
  senior: 3,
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

const EXTRA_ROLE_LABELS: Record<string, [string, string]> = {
  devops_cloud: ['Cloud & DevOps', 'Cloud & DevOps'],
  security: ['Cybersecurity', 'IT-säkerhet'],
  qa_test: ['QA & Testing', 'QA & Test'],
  embedded: ['Embedded & Hardware', 'Inbyggda system'],
  architecture: ['IT Architecture', 'IT-arkitektur'],
  ux_design: ['UX & Design', 'UX & Design'],
  it_management: ['IT Project & Product', 'IT-projekt & produkt'],
  it_support: ['IT Support & Ops', 'IT-support & drift'],
}

const ROLE_FALLBACK_RULES: [string, RegExp][] = [
  ['analytics_engineer', /analytics.?engineer/i],
  [
    'data_engineer',
    /data.?engineer|dataingenjör|data.?platform|dataplattform|\betl\b|data.?warehouse|\bdwh\b/i,
  ],
  ['data_scientist', /data.?scien|datavetare/i],
  [
    'ml_engineer',
    /machine.?learning|\bml.?(?:engineer|ops)|mlops|maskininlärning|deep.?learning|\bai\b|artificial intelligence|\bllm\b/i,
  ],
  ['bi_developer', /\bbi\b|business intelligence|power bi|rapportutvecklare/i],
  [
    'data_analyst',
    /data.?anal|webbanalytiker|produktanalytiker|bi[- ]?analytiker/i,
  ],
  ['frontend_developer', /front.?end|react|ux.?utvecklare|webbutvecklare/i],
  [
    'ux_design',
    /\bux\b|\bui\b|ux[- ]?designer|interaction.?designer|interaktionsdesigner|product.?designer|tjänstedesigner|service.?designer/i,
  ],
  [
    'security',
    /cyber.?security|it[- ]?säkerhet|informationssäkerhet|security.?engineer|soc[- ]?analyst|pentest|säkerhetsansvarig/i,
  ],
  [
    'devops_cloud',
    /\bdevops\b|\bsre\b|site reliability|cloud.?engineer|platform.?engineer|infrastruktur|systemadministratör|sysadmin|nätverkstekniker|network.?engineer|drifttekniker/i,
  ],
  [
    'qa_test',
    /\bqa\b|quality assurance|test.?engineer|testingenjör|testautomatiser|testledare|testare\b|verifiering|verification.?engineer/i,
  ],
  ['embedded', /\bembedded\b|inbyggda system|firmware|\bfpga\b|\bplc\b/i],
  [
    'architecture',
    /lösningsarkitekt|solution.?architect|enterprise.?architect|it[- ]?arkitekt|systemarkitekt|cloud.?architect/i,
  ],
  [
    'it_management',
    /projektledare|project.?manager|product.?owner|produktägare|scrum.?master|agile.?coach|systemförvaltare|applikationsförvaltare|engineering.?manager|it[- ]?chef|kravanalytiker|kravledare|systemanalytiker|systemutredare|affärskonsult|applikationskonsult|systemansvarig|it[- ]?strateg|it[- ]?samordnare|digitaliseringsledare|configuration.?manager|leveranskoordinator|business.?analyst/i,
  ],
  [
    'it_support',
    /supporttekniker|helpdesk|servicedesk|service.?desk|it[- ]?tekniker|datatekniker|it[- ]?support|teknisk support/i,
  ],
  [
    'systems_developer',
    /full.?stack|back.?end|\w*utvecklare\b|software (?:engineer|developer)|\bdeveloper\b|\bprogrammerare\b|systemutveckling|systemingenjör|systemdesigner|systems.?engineer|systemspecialist|mjukvaruingenjör|integratör/i,
  ],
]

/** Resolves a row's role family from facts.role, falling back to title rules and JobTech occupation. */
function inferRoleFamily(row: Row): { key: string; label: string } {
  const rawRole = row.facts?.role
  if (rawRole && rawRole !== 'other') {
    const prof = profileOf(rawRole)
    if (prof)
      return {
        key: prof,
        label: l(PROFILES[prof].names[0], PROFILES[prof].names[1]),
      }
    if (EXTRA_ROLE_LABELS[rawRole])
      return { key: rawRole, label: l(...EXTRA_ROLE_LABELS[rawRole]) }
    if (ROLE_NAMES[rawRole])
      return { key: rawRole, label: l(...ROLE_NAMES[rawRole]) }
  }
  const sources = [row.ad.headline, row.ad.occupation ?? '']
  for (const text of sources) {
    if (!text) continue
    for (const [key, pattern] of ROLE_FALLBACK_RULES) {
      if (pattern.test(text)) {
        if (key in PROFILES) {
          const p = PROFILES[key as keyof typeof PROFILES]
          return { key, label: l(p.names[0], p.names[1]) }
        }
        if (EXTRA_ROLE_LABELS[key])
          return { key, label: l(...EXTRA_ROLE_LABELS[key]) }
      }
    }
  }
  return { key: MISSING_GROUP, label: notSpecifiedLabel() }
}

/** Classifies a single canonical ad row into { key, label } for the requested dimension. */
export function classifyRow(
  row: Row,
  dim: GroupDim,
  employers?: Employers | null,
  orgs?: Organisations | null,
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
    return inferRoleFamily(row)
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
): Row[] {
  if (!selectedKeys.length) return rows
  const allowed = new Set(selectedKeys)
  return rows.filter((r) =>
    allowed.has(classifyRow(r, dim, employers, orgs).key),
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
): GroupOption[] {
  const map = new Map<string, GroupOption>()
  for (const r of rows) {
    const { key, label } = classifyRow(r, dim, employers, orgs)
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
): AdGroup[] {
  const effectiveSub = sub === dim ? 'none' : sub
  const map = new Map<string, AdGroup>()

  for (const r of rows) {
    const { key, label } = classifyRow(r, dim, employers, orgs)
    let group = map.get(key)
    if (!group) {
      group = {
        key,
        label,
        count: 0,
        rows: [],
        subgroups: [],
        tones: { junior: 0, mid: 0, senior: 0, none: 0 },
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
