/**
 * Pure builders for Contract Map and Employer Map bricks, feeding the shared 120fps
 * JobMapCanvas brick-wall engine with zero duplication.
 */
import { l } from '../i18n'
import { MISSING_GROUP, SNI_SECTIONS, notSpecifiedLabel } from './grouping'
import type {
  Award,
  Employer,
  Employers,
  ExpTone,
  Organisation,
  Organisations,
  Signals,
} from './model'
import { daysBetween, type Query } from './query'
import {
  ALL_SWEDEN,
  countyOf,
  inPlace,
  inProfile,
  placeOf,
  PROFILES,
} from './scope'
import { stackOf } from './stack'

export type ContractBrickPayload = {
  orgId: string
  org: Organisation
  award: Award
  industryLabel: string
  inNoticeSkills: string[]
  supplierSkills: string[]
}

export type EmployerBrickPayload = {
  orgId: string
  name: string
  employer?: Employer
  org?: Organisation
  industryLabel: string
  city: string
  employees: number | null
  revenue: number | null
  profit: number | null
  yearEnd: string | null
  openAds: number
  recentContracts: Award[]
  signalPercent: number | null
  signalReasons: string[]
  freshSignal: boolean
  topSkills: string[]
}

export type BrickItem = {
  id: string
  title: string
  subtitle: string
  tone: ExpTone
  skills: { name: string; matched: boolean }[]
  badge: { num: string; unit: string }
  kind: 'contract' | 'employer'
  contract?: ContractBrickPayload
  employer?: EmployerBrickPayload
}

export type BrickGroup = {
  key: string
  label: string
  count: number
  items: BrickItem[]
}

export type ContractGroupDim =
  'industry' | 'category' | 'kind' | 'employer' | 'buyer' | 'role'

export type EmployerGroupDim = 'industry' | 'size' | 'employer_type' | 'place'

const CONTRACT_CATEGORIES: Record<string, [string, string]> = {
  data_bi: ['Data & BI', 'Data & BI'],
  cloud_infra: ['Cloud & Infra', 'Moln & Infra'],
  app_web: ['App & System Dev', 'System- & webbutveckling'],
  cybersecurity: ['Cybersecurity', 'Cybersäkerhet'],
  ai_ml: ['AI & Automation', 'AI & Automation'],
  erp_license: ['ERP & SaaS Licenses', 'ERP & Licenser'],
  hardware_network: ['Hardware & Network', 'Hårdvara & Nätverk'],
  it_general: ['General IT', 'Övrig IT'],
}

const DELIVERY_LABELS: Record<string, [string, string]> = {
  consultancy: ['Consultancy', 'Konsultresurs'],
  managed_service: ['Managed service', 'Drift & förvaltning'],
  product_license: ['Product / license', 'Produkt / licens'],
  mixed: ['Mixed delivery', 'Blandad leverans'],
}

export const CONTRACT_GROUP_DIMS: {
  key: ContractGroupDim
  label: [string, string]
}[] = [
  { key: 'industry', label: ['Supplier industry', 'Leverantörsbransch'] },
  { key: 'category', label: ['Contract domain (AI)', 'Avtalsområde (AI)'] },
  { key: 'kind', label: ['Contract type', 'Avtalstyp'] },
  { key: 'employer', label: ['Winning supplier', 'Vinnande leverantör'] },
  { key: 'buyer', label: ['Public buyer', 'Upphandlare'] },
  { key: 'role', label: ['Role mentioned', 'Nämnd roll'] },
]

export const EMPLOYER_GROUP_DIMS: {
  key: EmployerGroupDim
  label: [string, string]
}[] = [
  { key: 'industry', label: ['Industry', 'Bransch'] },
  { key: 'size', label: ['Company size', 'Bolagsstorlek'] },
  { key: 'employer_type', label: ['Employer type', 'Arbetsgivartyp'] },
  { key: 'place', label: ['City', 'Ort'] },
]

function industryOf(emp?: Employer): { key: string; label: string } {
  const sec = emp?.section
  if (!sec?.code) return { key: MISSING_GROUP, label: notSpecifiedLabel() }
  const code = sec.code.trim().toUpperCase()
  const mapped = SNI_SECTIONS[code]
  return { key: code, label: mapped ? l(...mapped) : sec.text || code }
}

function compactValue(
  value: number | null,
  currency: string | null,
): { num: string; unit: string } | null {
  if (value == null || value <= 0) return null
  const unit =
    currency === 'EUR'
      ? '€'
      : currency === 'USD'
        ? '$'
        : !currency || currency === 'SEK'
          ? 'kr'
          : currency
  if (value >= 1_000_000_000) {
    const b = value / 1_000_000_000
    return { num: `${b >= 10 ? Math.round(b) : b.toFixed(1)}B`, unit }
  }
  if (value >= 1_000_000) {
    const m = value / 1_000_000
    return { num: `${m >= 10 ? Math.round(m) : m.toFixed(1)}M`, unit }
  }
  if (value >= 1_000) {
    return { num: `${Math.round(value / 1_000)}k`, unit }
  }
  return { num: String(Math.round(value)), unit }
}

function compactEmployees(n: number | null): { num: string; unit: string } {
  if (n == null || n < 0) return { num: '—', unit: '' }
  const unit = l('emp', 'anst')
  if (n >= 10_000) return { num: `${Math.round(n / 1_000)}k`, unit }
  if (n >= 1_000) return { num: `${(n / 1_000).toFixed(1)}k`, unit }
  return { num: String(n), unit }
}

function contractTone(a: Award): ExpTone {
  const highIntensity =
    a.intensity === 'high' || (a.kind !== 'framework' && a.winners === 1)
  if (highIntensity) return 'junior' // sage green: strongest single-winner signal
  if (a.kind === 'framework' || a.framework) return 'none' // neutral warm slate
  return 'mid' // warm amber: multi-winner / standard award
}

function contractKindBucket(a: Award): { key: string; label: string } {
  const highIntensity =
    a.intensity === 'high' || (a.kind !== 'framework' && a.winners === 1)
  if (highIntensity)
    return {
      key: 'single_winner',
      label: l('Single-winner contracts', 'Ensam vinnare (direktkontrakt)'),
    }
  if (a.kind === 'framework' || a.framework)
    return {
      key: 'framework',
      label: l('Framework agreements', 'Ramavtal'),
    }
  return {
    key: 'multi_award',
    label: l('Multi-winner awards', 'Flerpartstilldelningar'),
  }
}

function awardInCounty(a: Award, county: string | null): boolean {
  if (!county) return true
  const p = a.place
  if (!p || p.scope === 'unknown') return false
  if (p.scope === 'national' || p.scope === 'eea') return true
  return p.counties.includes(county)
}

export function buildContractGroups(
  orgs: Organisations | null,
  employers: Employers | null,
  query: Query,
  counties: Map<string, string>,
  todayDay: string,
  chosenSet: Set<string>,
): { groups: BrickGroup[]; total: number } {
  if (!orgs) return { groups: [], total: 0 }
  const dim = (
    CONTRACT_GROUP_DIMS.some((d) => d.key === query.group)
      ? query.group
      : 'industry'
  ) as ContractGroupDim
  const county = countyOf(query.place, counties)
  const pickedSkills = stackOf(query.skill)
  const needle = query.q.trim().toLowerCase()

  const buckets = new Map<string, { label: string; items: BrickItem[] }>()
  const seen = new Set<string>()
  let total = 0

  for (const [orgId, o] of Object.entries(orgs.organisations)) {
    const emp = employers?.employers[orgId]
    const ind = industryOf(emp)
    if (query.industry && ind.key !== query.industry) continue

    const supplierSkills = (o.skills?.asked ?? []).map(([s]) => s)

    for (const a of o.awards) {
      const id = `${a.publication_number}::${orgId}`
      if (seen.has(id)) continue
      seen.add(id)

      if (!awardInCounty(a, county)) continue
      if (needle) {
        const hay =
          `${a.title ?? ''} ${o.name} ${a.buyer ?? ''} ${ind.label} ${supplierSkills.join(' ')} ${(a.skills ?? []).map((s) => s.skill).join(' ')}`.toLowerCase()
        if (!hay.includes(needle)) continue
      }
      if (query.role) {
        // Award roles are profile keys already; ads carry their category.
        const wanted = query.role.split(',')
        const hasRole = (a.roles ?? []).some(([r]) => wanted.includes(r))
        if (!hasRole) continue
      }

      const noticeSkills = (a.skills ?? []).map((s) => s.skill)
      const combinedSkills = [...new Set([...noticeSkills, ...supplierSkills])]
      if (
        pickedSkills.length > 0 &&
        !pickedSkills.every((s) => combinedSkills.includes(s))
      ) {
        continue
      }

      const matched = combinedSkills.filter((s) => chosenSet.has(s))
      const ordered = [
        ...matched,
        ...combinedSkills.filter((s) => !chosenSet.has(s)),
      ].slice(0, 3)
      const matchedSet = new Set(matched)

      const valBadge = compactValue(a.value, a.currency)
      const ageDays = daysBetween(a.published, todayDay)
      const badge =
        valBadge ??
        (ageDays != null && ageDays >= 0
          ? { num: String(ageDays), unit: 'd' }
          : { num: 'TED', unit: '' })

      const kindTag =
        a.intensity === 'high' || (a.kind !== 'framework' && a.winners === 1)
          ? l('Single winner', 'Ensam vinnare')
          : a.kind === 'framework' || a.framework
            ? l('Framework', 'Ramavtal')
            : l('Award', 'Tilldelning')

      const catLabel =
        a.category && CONTRACT_CATEGORIES[a.category]
          ? l(...CONTRACT_CATEGORIES[a.category])
          : null
      const delivLabel =
        a.delivery_model && DELIVERY_LABELS[a.delivery_model]
          ? l(...DELIVERY_LABELS[a.delivery_model])
          : null
      const subtitle = [o.name, a.buyer, delivLabel ?? kindTag]
        .filter(Boolean)
        .join(' · ')

      const brickSkills = ordered.map((name) => ({
        name,
        matched: matchedSet.has(name),
      }))
      if (catLabel && brickSkills.length < 3) {
        brickSkills.unshift({ name: catLabel, matched: true })
      }

      const item: BrickItem = {
        id,
        title:
          a.title?.trim() ||
          l('Public IT procurement', 'Offentlig IT-upphandling'),
        subtitle,
        tone: contractTone(a),
        skills: brickSkills.slice(0, 3),
        badge,
        kind: 'contract',
        contract: {
          orgId,
          org: o,
          award: a,
          industryLabel: ind.label,
          inNoticeSkills: noticeSkills,
          supplierSkills,
        },
      }

      let groupKey = ind.key
      let groupLabel = ind.label
      if (dim === 'category') {
        groupKey = a.category || MISSING_GROUP
        groupLabel = catLabel || notSpecifiedLabel()
      } else if (dim === 'kind') {
        const kb = contractKindBucket(a)
        groupKey = kb.key
        groupLabel = kb.label
      } else if (dim === 'employer') {
        groupKey = orgId
        groupLabel = o.name
      } else if (dim === 'buyer') {
        const buyer = a.buyer?.trim()
        groupKey = buyer || MISSING_GROUP
        groupLabel = buyer || notSpecifiedLabel()
      } else if (dim === 'role') {
        const firstRole = a.roles?.[0]?.[0]
        if (firstRole && firstRole in PROFILES) {
          groupKey = firstRole
          groupLabel = l(
            PROFILES[firstRole as keyof typeof PROFILES].names[0],
            PROFILES[firstRole as keyof typeof PROFILES].names[1],
          )
        } else {
          groupKey = MISSING_GROUP
          groupLabel = notSpecifiedLabel()
        }
      }

      const bucket = buckets.get(groupKey)
      if (bucket) bucket.items.push(item)
      else buckets.set(groupKey, { label: groupLabel, items: [item] })
      total++
    }
  }

  // Sort items within each group: newest published first (or highest value if sort='deadline')
  const groups: BrickGroup[] = [...buckets.entries()].map(
    ([key, { label, items }]) => {
      items.sort((a, b) => {
        const aa = a.contract!.award
        const bb = b.contract!.award
        if (query.sort === 'deadline') {
          return (bb.value ?? -1) - (aa.value ?? -1)
        }
        return (bb.published ?? '').localeCompare(aa.published ?? '')
      })
      return { key, label, count: items.length, items }
    },
  )

  groups.sort((a, b) => {
    if (a.key === MISSING_GROUP && b.key !== MISSING_GROUP) return 1
    if (b.key === MISSING_GROUP && a.key !== MISSING_GROUP) return -1
    if (query.gsort === 'name') return a.label.localeCompare(b.label, 'sv')
    return b.count - a.count || a.label.localeCompare(b.label, 'sv')
  })

  return { groups, total }
}

function sizeBucket(employees: number | null): { key: string; label: string } {
  if (employees == null)
    return {
      key: MISSING_GROUP,
      label: l('Size not reported', 'Storlek ej angiven'),
    }
  if (employees >= 500)
    return {
      key: 'enterprise',
      label: l('Enterprise (500+)', 'Storbolag (500+)'),
    }
  if (employees >= 50)
    return { key: 'mid', label: l('Mid-size (50–499)', 'Medelstora (50–499)') }
  if (employees >= 10)
    return { key: 'small', label: l('Small (10–49)', 'Småbolag (10–49)') }
  return { key: 'micro', label: l('Micro (<10)', 'Mikrobolag (<10)') }
}

function empTypeBucket(
  emp?: Employer,
  org?: Organisation,
): { key: string; label: string } {
  if (org?.intermediary || emp?.intermediary)
    return {
      key: 'intermediary',
      label: l('Consultancy / staffing', 'Konsult / bemanning'),
    }
  const sector = org?.sector ?? emp?.sector
  if (sector === 'public')
    return { key: 'public', label: l('Public sector', 'Offentlig sektor') }
  if (sector === 'company')
    return { key: 'company', label: l('Private company', 'Aktiebolag') }
  return { key: MISSING_GROUP, label: notSpecifiedLabel() }
}

export function buildEmployerGroups(
  employers: Employers | null,
  orgs: Organisations | null,
  signals: Signals | null,
  query: Query,
  counties: Map<string, string>,
  chosenSet: Set<string>,
): { groups: BrickGroup[]; total: number } {
  if (!employers && !orgs) return { groups: [], total: 0 }
  const dim = (
    EMPLOYER_GROUP_DIMS.some((d) => d.key === query.group)
      ? query.group
      : 'industry'
  ) as EmployerGroupDim

  const pickedSkills = stackOf(query.skill)
  const whole = placeOf(query.place) === ALL_SWEDEN
  const needle = query.q.trim().toLowerCase()

  // Collect all unique org IDs from employers.json and organisations.json
  const allIds = new Set<string>([
    ...Object.keys(employers?.employers ?? {}),
    ...Object.keys(orgs?.organisations ?? {}),
  ])

  const buckets = new Map<string, { label: string; items: BrickItem[] }>()
  let total = 0

  for (const orgId of allIds) {
    const emp = employers?.employers[orgId]
    const org = orgs?.organisations[orgId]
    const sig = signals?.gate.passed ? signals.employers[orgId] : undefined
    if (needle) {
      const hay =
        `${org?.name ?? emp?.name ?? ''} ${org?.hq_city ?? emp?.municipalities[0]?.[0] ?? ''} ${(emp?.features ?? []).map(([s]) => s).join(' ')} ${(org?.skills?.asked ?? []).map(([s]) => s).join(' ')}`.toLowerCase()
      if (!hay.includes(needle)) continue
    }

    const openAds =
      (org?.open.ads ?? 0) +
      (org?.open.elsewhere ?? 0) +
      (org?.open.career_board ?? 0) +
      (org ? 0 : (emp?.open ?? 0))
    const recentContracts = org?.awards ?? []
    const latestYear = emp?.years?.length
      ? emp.years[emp.years.length - 1]
      : undefined
    const employees = latestYear?.employees ?? null

    // Only include active or notable IT employers (open ads, contracts, signal, or Bolagsverket data with ads history)
    if (
      openAds === 0 &&
      recentContracts.length === 0 &&
      !sig &&
      !(emp && emp.ads >= 3)
    ) {
      continue
    }

    const ind = industryOf(emp)
    if (query.industry && ind.key !== query.industry) continue

    const empCities = (emp?.municipalities ?? []).map(([m]) => m)
    const primaryCity = empCities[0] ?? org?.hq_city ?? ''
    if (!whole) {
      const matchesPlace =
        empCities.some((m) =>
          inPlace(m, counties.get(m) ?? null, query.place),
        ) ||
        (primaryCity
          ? inPlace(primaryCity, counties.get(primaryCity) ?? null, query.place)
          : false)
      if (!matchesPlace) continue
    }

    if (query.role) {
      const empRoles = (emp?.roles ?? []).map(([r]) => r)
      if (!empRoles.some((r) => inProfile(r, query.role))) continue
    }

    const topSkills = [
      ...new Set([
        ...(org?.skills?.asked ?? []).map(([s]) => s),
        ...(emp?.features ?? []).map(([s]) => s),
      ]),
    ]
    if (
      pickedSkills.length > 0 &&
      !pickedSkills.every((s) => topSkills.includes(s))
    ) {
      continue
    }

    const matched = topSkills.filter((s) => chosenSet.has(s))
    const ordered = [
      ...matched,
      ...topSkills.filter((s) => !chosenSet.has(s)),
    ].slice(0, 3)
    const matchedSet = new Set(matched)

    const name = (org?.name ?? emp?.name ?? orgId).trim()
    const tone: ExpTone =
      recentContracts.length > 0 ||
      sig?.fresh_signal ||
      (sig != null && sig.percent >= 50)
        ? 'junior' // sage green: active contract / strong hiring signal
        : openAds > 0
          ? 'mid' // warm amber: currently hiring
          : 'none' // neutral warm espresso

    const subParts: string[] = []
    if (primaryCity) subParts.push(primaryCity)
    if (openAds > 0) subParts.push(l(`${openAds} open`, `${openAds} öppna`))
    if (recentContracts.length > 0)
      subParts.push(
        l(
          `${recentContracts.length} contracts`,
          `${recentContracts.length} kontrakt`,
        ),
      )
    else if (sig && sig.percent >= 40)
      subParts.push(`${sig.percent}% ${l('signal', 'signal')}`)

    const item: BrickItem = {
      id: orgId,
      title: name,
      subtitle: subParts.join(' · ') || ind.label,
      tone,
      skills: ordered.map((s) => ({ name: s, matched: matchedSet.has(s) })),
      badge: compactEmployees(employees),
      kind: 'employer',
      employer: {
        orgId,
        name,
        employer: emp,
        org,
        industryLabel: ind.label,
        city: primaryCity,
        employees,
        revenue: latestYear?.revenue ?? null,
        profit: latestYear?.profit ?? null,
        yearEnd: latestYear?.year_end ?? null,
        openAds,
        recentContracts,
        signalPercent: sig?.percent ?? null,
        signalReasons: sig?.reasons ?? [],
        freshSignal: Boolean(sig?.fresh_signal),
        topSkills: topSkills.slice(0, 12),
      },
    }

    let groupKey = ind.key
    let groupLabel = ind.label
    if (dim === 'size') {
      const sb = sizeBucket(employees)
      groupKey = sb.key
      groupLabel = sb.label
    } else if (dim === 'employer_type') {
      const tb = empTypeBucket(emp, org)
      groupKey = tb.key
      groupLabel = tb.label
    } else if (dim === 'place') {
      groupKey = primaryCity || MISSING_GROUP
      groupLabel = primaryCity || notSpecifiedLabel()
    }

    const bucket = buckets.get(groupKey)
    if (bucket) bucket.items.push(item)
    else buckets.set(groupKey, { label: groupLabel, items: [item] })
    total++
  }

  const groups: BrickGroup[] = [...buckets.entries()].map(
    ([key, { label, items }]) => {
      items.sort((a, b) => {
        const ae = a.employer!
        const be = b.employer!
        if (query.sort === 'deadline') {
          return (be.employees ?? -1) - (ae.employees ?? -1)
        }
        if (query.sort === 'published') {
          return (
            be.recentContracts.length - ae.recentContracts.length ||
            be.openAds - ae.openAds
          )
        }
        return (
          be.openAds - ae.openAds ||
          be.recentContracts.length - ae.recentContracts.length ||
          (be.employees ?? -1) - (ae.employees ?? -1)
        )
      })
      return { key, label, count: items.length, items }
    },
  )

  groups.sort((a, b) => {
    if (a.key === MISSING_GROUP && b.key !== MISSING_GROUP) return 1
    if (b.key === MISSING_GROUP && a.key !== MISSING_GROUP) return -1
    if (query.gsort === 'name') return a.label.localeCompare(b.label, 'sv')
    return b.count - a.count || a.label.localeCompare(b.label, 'sv')
  })

  return { groups, total }
}
