/**
 * Employers view: floating EditorialRail on the left + grouped jobBricks wall on the right.
 * Powered by the lightweight partitioned employers/index.json (with graceful fallback to
 * organisations.json + employers.json) and real user-stack overlap matching.
 * Clicking any employer brick opens its shareable tabbed Company Dossier.
 */
import { useEffect, useMemo, useState } from 'react'
import { l } from '../i18n'
import { loaded, useJson } from '../useJson'
import BrickSurface, { useIsMobile } from './BrickSurface'
import { EmployerPreview } from './BrickLightbox'
import EmployerList from './EmployerList'
import type { Row } from './data'
import {
  EditorialRail,
  RailField,
  RailInline,
  RailLegend,
  RailList,
  RailOption,
  RailSection,
} from './EditorialRail'
import EmployerDossier, { type DossierTab } from './EmployerDossier'
import {
  computeEmployerStackMatch,
  formatPctSigned,
  normalizeUserStack,
  type EmployerIndexFile,
  type EmployerStackMatch,
} from './employerMatch'
import type { Query } from './query'
import { SNI_SECTIONS } from './grouping'
import type { BrickGroup } from './mapBricks'
import {
  orgOpenCount,
  type Employers,
  type ExpTone,
  type Organisations,
  type Signals,
} from './model'

type EmpGroup = 'activity' | 'type' | 'industry' | 'size' | 'stack'
type EmpSort =
  | 'stack'
  | 'open'
  | 'junior'
  | 'ads12m'
  | 'emp_growth'
  | 'rev_growth'
  | 'contracts'
  | 'employees'
  | 'name'
type EmpTypeFilter =
  | ''
  | 'product_or_direct'
  | 'consulting'
  | 'staffing_recruitment'
  | 'public_sector'
  | 'unknown'
type EmpSizeFilter =
  | ''
  | 'micro_1_9'
  | 'small_10_49'
  | 'medium_50_249'
  | 'large_250_plus'
  | 'unknown'

type EmployerEntry = {
  num: string
  name: string
  legalName: string
  domain: string | null
  open: number
  ads12m: number
  adsTotal: number
  lastAd: string | null
  hiringStatus: string
  juniorOpen: number
  junior12m: number
  juniorTotal: number
  grad12m: number
  awards: number
  awards12m: number
  chance: number
  employees: number | null
  empYoyPct: number | null
  revYoyPct: number | null
  isWorkforceGrowing: boolean
  isRevenueGrowing: boolean
  finYears: number
  sizeBand: string
  city: string
  businessModel: string
  isPublic: boolean
  insolvency: boolean
  industryLabel: string
  skills: string[]
  roles: string[]
  capabilities: string[]
  shardPath?: string
  stackMatch: EmployerStackMatch
}

type Props = {
  selectedOrg?: string
  selectedSection?: DossierTab
  onSelectSection?: (section: DossierTab) => void
  rows: Row[]
  /** The page's query: what is unfolded on a phone is kept in the address. */
  query: Query
  onQuery: (q: Query) => void
  jobHref: (id: string) => string
  userStack?: string[]
  onSelectOrg: (orgNumber: string) => void
  onOpenAd: (id: string) => void
  onOpenContract?: (publicationNumber: string, orgNumber: string) => void
  onSkill: (skill: string) => void
  onFilterEmployerAds?: (orgNumber: string) => void
  onBack?: () => void
  backLabel?: string
}

const fmtEmployees = (n: number) =>
  n >= 1000
    ? `${(n / 1000).toFixed(n >= 10000 ? 0 : 1)}k`
    : String(Math.round(n))

const EMP_STATE_KEY = 'jobbricks-employers-filters-v2'

type SavedEmpState = {
  q?: string
  groupBy?: EmpGroup
  sortBy?: EmpSort
  typeFilter?: EmpTypeFilter
  industryFilter?: string
  sizeFilter?: EmpSizeFilter
  cityFilter?: string
  capabilityFilter?: string
  onlyOpen?: boolean
  onlyZeroOpen?: boolean
  onlyJunior?: boolean
  onlyGrad?: boolean
  onlyGrowing?: boolean
  onlyRevGrowing?: boolean
  onlyContracts?: boolean
  onlyStackMatch?: boolean
}

function readEmpState(): SavedEmpState {
  try {
    const raw = sessionStorage.getItem(EMP_STATE_KEY)
    return raw ? (JSON.parse(raw) as SavedEmpState) : {}
  } catch {
    return {}
  }
}

const SIZE_LABELS: Record<string, [string, string]> = {
  large_250_plus: ['Large (250+)', 'Stora (250+)'],
  medium_50_249: ['Medium (50–249)', 'Medelstora (50–249)'],
  small_10_49: ['Small (10–49)', 'Små (10–49)'],
  micro_1_9: ['Micro (1–9)', 'Mikro (1–9)'],
  unknown: ['Size not reported', 'Storlek saknas'],
}

const BIZ_LABELS: Record<string, [string, string]> = {
  product_or_direct: ['Product & direct', 'Produkt & direkt'],
  consulting: ['Consulting', 'Konsultbolag'],
  staffing_recruitment: ['Staffing & recruitment', 'Bemanning & rekrytering'],
  public_sector: ['Public sector', 'Offentlig sektor'],
  unknown: ['Other', 'Övrigt'],
}

export default function EmployersView({
  selectedOrg,
  selectedSection,
  onSelectSection,
  rows,
  query,
  onQuery,
  jobHref,
  userStack = [],
  onSelectOrg,
  onOpenAd,
  onOpenContract,
  onSkill,
  onFilterEmployerAds,
  onBack,
  backLabel,
}: Props) {
  const indexFile = loaded(
    useJson<EmployerIndexFile>('job-assistant/employers/index.json'),
  )
  const employersFile = loaded(
    useJson<Employers>('job-assistant/employers.json'),
  )
  const orgsFile = loaded(
    useJson<Organisations>('job-assistant/organisations.json'),
  )
  const signalsFile = loaded(useJson<Signals>('job-assistant/signals.json'))

  const isMobile = useIsMobile()
  const userStackKey = userStack.join('\0')
  const cleanUserStack = useMemo(
    () => normalizeUserStack(userStackKey ? userStackKey.split('\0') : []),
    [userStackKey],
  )
  const chosenSkillSet = useMemo(() => {
    const set = new Set<string>()
    for (const s of cleanUserStack) {
      set.add(s)
      set.add(s.toLowerCase())
    }
    return set
  }, [cleanUserStack])

  const initial = useMemo(readEmpState, [])
  const [q, setQ] = useState(initial.q ?? '')
  const [previewOrg, setPreviewOrg] = useState<string | null>(null)
  const [groupBy, setGroupBy] = useState<EmpGroup>(
    initial.groupBy ?? 'activity',
  )
  const [sortBy, setSortBy] = useState<EmpSort>(
    initial.sortBy ?? (cleanUserStack.length > 0 ? 'stack' : 'open'),
  )
  const [typeFilter, setTypeFilter] = useState<EmpTypeFilter>(
    initial.typeFilter ?? '',
  )
  const [industryFilter, setIndustryFilter] = useState(
    initial.industryFilter ?? '',
  )
  const [sizeFilter, setSizeFilter] = useState<EmpSizeFilter>(
    initial.sizeFilter ?? '',
  )
  const [cityFilter, setCityFilter] = useState(initial.cityFilter ?? '')
  const [onlyOpen, setOnlyOpen] = useState(Boolean(initial.onlyOpen))
  const [onlyZeroOpen, setOnlyZeroOpen] = useState(
    Boolean(initial.onlyZeroOpen),
  )
  const [onlyJunior, setOnlyJunior] = useState(Boolean(initial.onlyJunior))
  const [onlyGrad, setOnlyGrad] = useState(Boolean(initial.onlyGrad))
  const [onlyGrowing, setOnlyGrowing] = useState(Boolean(initial.onlyGrowing))
  const [onlyRevGrowing, setOnlyRevGrowing] = useState(
    Boolean(initial.onlyRevGrowing),
  )
  const [capabilityFilter, setCapabilityFilter] = useState(
    initial.capabilityFilter ?? '',
  )
  const [onlyContracts, setOnlyContracts] = useState(
    Boolean(initial.onlyContracts),
  )
  const [onlyStackMatch, setOnlyStackMatch] = useState(
    Boolean(initial.onlyStackMatch),
  )
  const [moreFiltersOpen, setMoreFiltersOpen] = useState(() =>
    Boolean(
      initial.onlyJunior ||
      initial.onlyGrad ||
      initial.onlyGrowing ||
      initial.onlyRevGrowing ||
      initial.capabilityFilter ||
      initial.onlyContracts,
    ),
  )
  const [focusedGroup, setFocusedGroup] = useState<string | null>(null)

  useEffect(() => {
    try {
      sessionStorage.setItem(
        EMP_STATE_KEY,
        JSON.stringify({
          q,
          groupBy,
          sortBy,
          typeFilter,
          industryFilter,
          sizeFilter,
          cityFilter,
          capabilityFilter,
          onlyOpen,
          onlyZeroOpen,
          onlyJunior,
          onlyGrad,
          onlyGrowing,
          onlyRevGrowing,
          onlyContracts,
          onlyStackMatch,
        }),
      )
    } catch {
      // ignore storage errors in private browsing
    }
  }, [
    q,
    groupBy,
    sortBy,
    typeFilter,
    industryFilter,
    sizeFilter,
    cityFilter,
    capabilityFilter,
    onlyOpen,
    onlyZeroOpen,
    onlyJunior,
    onlyGrad,
    onlyGrowing,
    onlyRevGrowing,
    onlyContracts,
    onlyStackMatch,
  ])

  const allEntries = useMemo<EmployerEntry[]>(() => {
    if (indexFile && indexFile.employers.length > 0) {
      return indexFile.employers.map((it) => {
        const skills = it.top_skills ?? []
        const stackMatch = computeEmployerStackMatch(skills, cleanUserStack, {
          openCount: it.open,
          ads12m: it.ads_12m ?? 0,
          junior12m: it.junior_12m ?? 0,
        })
        const biz = it.business_model ?? 'unknown'
        return {
          num: it.org,
          name: it.name,
          legalName: it.legal_name ?? '',
          domain: it.domain ?? null,
          open: it.open,
          ads12m: it.ads_12m ?? 0,
          adsTotal: it.ads_total ?? 0,
          lastAd: it.last_ad ?? null,
          hiringStatus: it.hiring_status,
          juniorOpen: it.junior_open ?? 0,
          junior12m: it.junior_12m ?? 0,
          juniorTotal: it.junior_total ?? 0,
          grad12m: it.grad_12m ?? 0,
          awards: it.ted_count ?? 0,
          awards12m: it.ted_12m ?? 0,
          chance: signalsFile?.employers[it.org]?.percent ?? 0,
          employees: it.employees ?? null,
          empYoyPct: it.emp_yoy_pct ?? null,
          revYoyPct: it.rev_yoy_pct ?? null,
          isWorkforceGrowing: Boolean(it.is_workforce_growing),
          isRevenueGrowing: Boolean(it.is_revenue_growing),
          finYears: it.fin_years ?? 0,
          sizeBand: it.size_band ?? 'unknown',
          city: it.city ?? '',
          businessModel: biz,
          isPublic: it.sector === 'public' || biz === 'public_sector',
          insolvency: Boolean(
            orgsFile?.organisations[it.org]?.insolvency_warning,
          ),
          industryLabel: it.industry ?? '',
          skills,
          roles: it.top_roles ?? [],
          capabilities: it.capabilities ?? [],
          shardPath: it.shard_path,
          stackMatch,
        }
      })
    }

    // Fallback for environments where employers/index.json has not yet been exported
    const map = new Map<string, EmployerEntry>()
    if (orgsFile) {
      for (const [num, o] of Object.entries(orgsFile.organisations)) {
        const skills = (o.skills?.asked ?? []).slice(0, 8).map(([s]) => s)
        const open = orgOpenCount(o)
        const isPublic = o.sector === 'public'
        const biz = isPublic
          ? 'public_sector'
          : o.intermediary
            ? 'consulting'
            : 'product_or_direct'
        map.set(num, {
          num,
          name: o.name,
          legalName: o.legal_name ?? '',
          domain: null,
          open,
          ads12m: 0,
          adsTotal: open,
          lastAd: null,
          hiringStatus:
            open > 0
              ? 'hiring_now'
              : (o.awards?.length ?? 0) > 0
                ? 'contracts_only'
                : 'inactive',
          juniorOpen: 0,
          junior12m: 0,
          juniorTotal: 0,
          grad12m: 0,
          awards: o.awards?.length ?? 0,
          awards12m: 0,
          chance: signalsFile?.employers[num]?.percent ?? 0,
          employees: null,
          empYoyPct: null,
          revYoyPct: null,
          isWorkforceGrowing: false,
          isRevenueGrowing: false,
          finYears: 0,
          sizeBand: 'unknown',
          city: o.hq_city ?? '',
          businessModel: biz,
          isPublic,
          insolvency: Boolean(o.insolvency_warning),
          industryLabel: '',
          skills,
          roles: [],
          capabilities: [],
          stackMatch: computeEmployerStackMatch(skills, cleanUserStack, {
            openCount: open,
          }),
        })
      }
    }
    if (employersFile) {
      for (const [num, e] of Object.entries(employersFile.employers)) {
        const latestStaff =
          e.years
            ?.slice()
            .reverse()
            .find((y) => y.employees != null)?.employees ?? null
        const secCode = e.section?.code ?? ''
        const secLabel = secCode
          ? SNI_SECTIONS[secCode]
            ? l(...SNI_SECTIONS[secCode])
            : (e.section?.text ?? secCode)
          : ''
        const cur = map.get(num)
        if (cur) {
          cur.open = Math.max(cur.open, e.open)
          cur.ads12m = e.ads
          cur.adsTotal = Math.max(cur.adsTotal, e.ads)
          cur.employees = latestStaff
          if (cur.open === 0 && e.ads > 0)
            cur.hiringStatus = 'historically_active'
          if (!cur.city && e.municipalities[0])
            cur.city = e.municipalities[0][0]
          if (secLabel) cur.industryLabel = secLabel
          if (cur.skills.length === 0 && e.features.length > 0) {
            cur.skills = e.features.slice(0, 8).map(([s]) => s)
            cur.stackMatch = computeEmployerStackMatch(
              cur.skills,
              cleanUserStack,
              { openCount: cur.open, ads12m: cur.ads12m },
            )
          }
        }
      }
    }
    return [...map.values()]
  }, [indexFile, orgsFile, employersFile, signalsFile, cleanUserStack])

  const topCities = useMemo(() => {
    const counts = new Map<string, number>()
    for (const e of allEntries) {
      if (e.city) counts.set(e.city, (counts.get(e.city) ?? 0) + 1)
    }
    return [...counts.entries()].sort((a, b) => b[1] - a[1]).slice(0, 18)
  }, [allEntries])

  const topIndustries = useMemo(() => {
    const counts = new Map<string, number>()
    for (const e of allEntries) {
      if (e.industryLabel)
        counts.set(e.industryLabel, (counts.get(e.industryLabel) ?? 0) + 1)
    }
    return [...counts.entries()].sort((a, b) => b[1] - a[1]).slice(0, 14)
  }, [allEntries])

  const resetAllFilters = () => {
    setQ('')
    setTypeFilter('')
    setIndustryFilter('')
    setSizeFilter('')
    setCityFilter('')
    setCapabilityFilter('')
    setOnlyOpen(false)
    setOnlyZeroOpen(false)
    setOnlyJunior(false)
    setOnlyGrad(false)
    setOnlyGrowing(false)
    setOnlyRevGrowing(false)
    setOnlyContracts(false)
    setOnlyStackMatch(false)
  }

  const filtered = useMemo(() => {
    const needle = q.trim().toLowerCase()
    const list = allEntries.filter((item) => {
      if (
        needle &&
        !item.name.toLowerCase().includes(needle) &&
        !item.legalName.toLowerCase().includes(needle) &&
        !item.num.includes(needle.replace(/-/g, '')) &&
        !item.city.toLowerCase().includes(needle) &&
        !item.industryLabel.toLowerCase().includes(needle) &&
        !item.skills.some((s) => s.toLowerCase().includes(needle))
      )
        return false
      if (typeFilter && item.businessModel !== typeFilter) return false
      if (industryFilter === '__unknown__') {
        if (item.industryLabel) return false
      } else if (industryFilter && item.industryLabel !== industryFilter) {
        return false
      }
      if (sizeFilter && item.sizeBand !== sizeFilter) return false
      if (cityFilter && item.city !== cityFilter) return false
      if (capabilityFilter && !item.capabilities.includes(capabilityFilter))
        return false
      if (onlyOpen && item.open === 0) return false
      if (onlyZeroOpen && (item.open > 0 || item.adsTotal === 0)) return false
      if (onlyJunior && item.juniorTotal === 0 && item.juniorOpen === 0)
        return false
      if (onlyGrad && item.grad12m === 0) return false
      if (onlyGrowing && !item.isWorkforceGrowing) return false
      if (onlyRevGrowing && !item.isRevenueGrowing) return false
      if (onlyContracts && item.awards === 0) return false
      if (
        onlyStackMatch &&
        cleanUserStack.length > 0 &&
        item.stackMatch.overlapCount === 0
      )
        return false
      return true
    })
    return list.sort((a, b) => {
      if (sortBy === 'stack' && cleanUserStack.length > 0)
        return (
          b.stackMatch.overlapCount - a.stackMatch.overlapCount ||
          b.stackMatch.score - a.stackMatch.score ||
          b.open - a.open ||
          b.ads12m - a.ads12m
        )
      if (sortBy === 'junior')
        return (
          b.juniorOpen - a.juniorOpen ||
          b.junior12m - a.junior12m ||
          b.juniorTotal - a.juniorTotal ||
          b.open - a.open
        )
      if (sortBy === 'ads12m')
        return b.ads12m - a.ads12m || b.adsTotal - a.adsTotal
      if (sortBy === 'emp_growth')
        return (
          (b.empYoyPct ?? -99) - (a.empYoyPct ?? -99) ||
          (b.employees ?? -1) - (a.employees ?? -1)
        )
      if (sortBy === 'rev_growth')
        return (
          (b.revYoyPct ?? -99) - (a.revYoyPct ?? -99) || b.ads12m - a.ads12m
        )
      if (sortBy === 'employees')
        return (b.employees ?? -1) - (a.employees ?? -1) || b.open - a.open
      if (sortBy === 'contracts')
        return (
          b.awards12m - a.awards12m || b.awards - a.awards || b.open - a.open
        )
      if (sortBy === 'name') return a.name.localeCompare(b.name, 'sv')
      return (
        b.open - a.open ||
        b.ads12m - a.ads12m ||
        b.awards - a.awards ||
        a.name.localeCompare(b.name, 'sv')
      )
    })
  }, [
    allEntries,
    q,
    typeFilter,
    industryFilter,
    sizeFilter,
    cityFilter,
    onlyOpen,
    onlyZeroOpen,
    onlyJunior,
    onlyGrad,
    onlyGrowing,
    onlyRevGrowing,
    capabilityFilter,
    onlyContracts,
    onlyStackMatch,
    sortBy,
    cleanUserStack.length,
  ])

  const brickGroups = useMemo<BrickGroup[]>(() => {
    const slice = filtered.slice(0, 600)
    const buckets = new Map<string, { label: string; items: EmployerEntry[] }>()
    const add = (key: string, label: string, item: EmployerEntry) => {
      const existing = buckets.get(key)
      if (existing) existing.items.push(item)
      else buckets.set(key, { label, items: [item] })
    }
    for (const item of slice) {
      if (groupBy === 'stack' && cleanUserStack.length > 0) {
        if (item.stackMatch.overlapCount >= 3)
          add(
            'strong_stack',
            l(
              'Strong stack overlap (3+ skills)',
              'Stark stackträff (3+ tekniker)',
            ),
            item,
          )
        else if (item.stackMatch.overlapCount >= 1)
          add(
            'some_stack',
            l('Matching 1–2 stack skills', 'Matchar 1–2 tekniker'),
            item,
          )
        else
          add('other_stack', l('Other employers', 'Övriga arbetsgivare'), item)
      } else if (groupBy === 'type') {
        const lbl = BIZ_LABELS[item.businessModel] ?? BIZ_LABELS.unknown
        add(item.businessModel, l(...lbl), item)
      } else if (groupBy === 'industry') {
        add(
          item.industryLabel || '__none__',
          item.industryLabel || l('Other / not stated', 'Övrigt / ej angivet'),
          item,
        )
      } else if (groupBy === 'size') {
        const lbl = SIZE_LABELS[item.sizeBand] ?? SIZE_LABELS.unknown
        add(item.sizeBand, l(...lbl), item)
      } else {
        if (item.insolvency)
          add('risk', l('Insolvency warning', 'Obeståndsvarning'), item)
        else if (item.open >= 3)
          add(
            'active',
            l('Hiring actively (3+ open)', 'Rekryterar aktivt (3+ öppna)'),
            item,
          )
        else if (item.open > 0)
          add('open', l('Open roles right now', 'Öppna roller just nu'), item)
        else if (item.adsTotal > 0)
          add(
            'proactive',
            l(
              'Previously advertised · No open roles',
              'Annonserat tidigare · Inga öppna roller',
            ),
            item,
          )
        else
          add(
            'contracts',
            l('Public contract suppliers', 'Offentliga kontraktsleverantörer'),
            item,
          )
      }
    }
    return [...buckets.entries()].map(([key, bucket]) => ({
      key,
      label: bucket.label,
      count: bucket.items.length,
      items: bucket.items.map((item) => {
        const tone: ExpTone = item.insolvency
          ? 'senior'
          : item.open > 0
            ? 'junior'
            : 'none'
        const badge =
          sortBy === 'stack' && item.stackMatch.overlapCount > 0
            ? {
                num: `${item.stackMatch.overlapCount}/${item.stackMatch.stackSize}`,
                unit: 'fit',
              }
            : sortBy === 'junior' &&
                (item.junior12m > 0 || item.juniorTotal > 0)
              ? { num: String(item.junior12m || item.juniorTotal), unit: 'jr' }
              : sortBy === 'emp_growth' && item.empYoyPct != null
                ? { num: formatPctSigned(item.empYoyPct), unit: 'emp' }
                : sortBy === 'rev_growth' && item.revYoyPct != null
                  ? { num: formatPctSigned(item.revYoyPct), unit: 'rev' }
                  : sortBy === 'employees' && item.employees != null
                    ? { num: fmtEmployees(item.employees), unit: 'emp' }
                    : sortBy === 'contracts' && item.awards > 0
                      ? { num: String(item.awards), unit: l('con', 'kon') }
                      : sortBy === 'ads12m' && item.ads12m > 0
                        ? { num: String(item.ads12m), unit: '12m' }
                        : item.open > 0
                          ? { num: String(item.open), unit: 'open' }
                          : item.ads12m > 0
                            ? { num: String(item.ads12m), unit: '12m' }
                            : item.employees != null
                              ? {
                                  num: fmtEmployees(item.employees),
                                  unit: 'emp',
                                }
                              : { num: '–', unit: '' }
        const sub = [
          item.city,
          item.industryLabel ||
            l(...(BIZ_LABELS[item.businessModel] ?? BIZ_LABELS.unknown)),
        ]
          .filter(Boolean)
          .join(' · ')
        const cleanName = item.name.replace(/\s+/g, ' ').trim()
        // Order user-matched skills first so #60a5fa sky-blue highlights appear immediately
        const orderedSkills = [...item.skills].sort((a, b) => {
          const am =
            chosenSkillSet.has(a) || chosenSkillSet.has(a.toLowerCase()) ? 1 : 0
          const bm =
            chosenSkillSet.has(b) || chosenSkillSet.has(b.toLowerCase()) ? 1 : 0
          return bm - am
        })
        return {
          id: item.num,
          title: cleanName,
          subtitle: sub,
          tone,
          skills: orderedSkills.slice(0, 3).map((s, i) => ({
            name: s,
            matched:
              chosenSkillSet.size > 0
                ? chosenSkillSet.has(s) || chosenSkillSet.has(s.toLowerCase())
                : i < 2,
          })),
          badge,
          kind: 'employer' as const,
        }
      }),
    }))
  }, [filtered, groupBy, sortBy, cleanUserStack.length, chosenSkillSet])

  const openAdsForOrg = useMemo(
    () =>
      selectedOrg
        ? rows.filter(
            (r) => !r.ad.removed_at && r.ad.organisation_number === selectedOrg,
          )
        : [],
    [rows, selectedOrg],
  )

  const selectedEntry = useMemo(
    () =>
      selectedOrg ? allEntries.find((e) => e.num === selectedOrg) : undefined,
    [allEntries, selectedOrg],
  )

  const hasFilters = Boolean(
    q.trim() ||
    typeFilter ||
    industryFilter ||
    sizeFilter ||
    cityFilter ||
    onlyOpen ||
    onlyZeroOpen ||
    onlyJunior ||
    onlyGrad ||
    onlyGrowing ||
    onlyRevGrowing ||
    capabilityFilter ||
    onlyContracts ||
    onlyStackMatch,
  )

  if (!indexFile && !orgsFile && !employersFile) {
    return (
      <p className="ja-empty" role="status">
        {l('Loading employers…', 'Laddar arbetsgivare…')}
      </p>
    )
  }

  if (selectedOrg) {
    return (
      <div className="jb-dossier-stage">
        <EmployerDossier
          key={selectedOrg}
          orgNumber={selectedOrg}
          section={selectedSection}
          onSectionChange={onSelectSection}
          shardPath={selectedEntry?.shardPath}
          userStack={cleanUserStack}
          org={orgsFile?.organisations[selectedOrg]}
          emp={employersFile?.employers[selectedOrg]}
          employersFile={employersFile ?? undefined}
          orgsFile={orgsFile ?? undefined}
          signal={signalsFile?.employers[selectedOrg]}
          openAds={openAdsForOrg}
          allRows={rows}
          onOpenAd={onOpenAd}
          onOpenContract={onOpenContract}
          onSelectOrg={onSelectOrg}
          onSkill={onSkill}
          onFilterEmployerAds={onFilterEmployerAds}
          onBack={onBack}
          backLabel={backLabel}
        />
      </div>
    )
  }

  const empty = l(
    'No employer matches your filters.',
    'Inget bolag matchar filtren.',
  )
  return (
    <div className="jb-rail-layout">
      <EditorialRail
        title={l('Employers', 'Arbetsgivare')}
        ariaLabel={l('Employer filters', 'Arbetsgivarfilter')}
        footer={
          filtered.length > 600
            ? l(
                `Showing 600 of ${filtered.length.toLocaleString()} employers`,
                `Visar 600 av ${filtered.length.toLocaleString()} bolag`,
              )
            : `${filtered.length.toLocaleString()} ${l('employers', 'bolag')}`
        }
        onReset={hasFilters ? resetAllFilters : undefined}
      >
        {!isMobile && (
          <RailLegend
            items={[
              {
                tone: 'junior',
                label: l('Currently hiring', 'Rekryterar nu'),
              },
              {
                tone: 'none',
                label: l('No current vacancies', 'Inga öppna tjänster'),
              },
              {
                tone: 'senior',
                label: l('Insolvency warning', 'Obeståndsvarning'),
              },
            ]}
          />
        )}

        <RailField label={l('Search', 'Sök')}>
          <input
            type="search"
            className="jm-ed-select"
            value={q}
            onChange={(e) => setQ(e.target.value)}
            placeholder={l(
              'Company, city, tech, org nr…',
              'Bolag, stad, teknik, org.nr…',
            )}
            aria-label={l('Search employer', 'Sök arbetsgivare')}
          />
        </RailField>

        {!isMobile && (
          <RailSection title={l('Group by', 'Gruppera')}>
            <RailList>
              <RailOption
                large
                active={groupBy === 'activity'}
                onClick={() => setGroupBy('activity')}
              >
                {l('Hiring status', 'Rekryteringsstatus')}
              </RailOption>
              {cleanUserStack.length > 0 && (
                <RailOption
                  large
                  active={groupBy === 'stack'}
                  onClick={() => setGroupBy('stack')}
                >
                  {l('My stack fit', 'Stackmatchning')}
                </RailOption>
              )}
              <RailOption
                large
                active={groupBy === 'type'}
                onClick={() => setGroupBy('type')}
              >
                {l('Business model', 'Affärsmodell')}
              </RailOption>
              <RailOption
                large
                active={groupBy === 'industry'}
                onClick={() => setGroupBy('industry')}
              >
                {l('Industry', 'Bransch')}
              </RailOption>
              <RailOption
                large
                active={groupBy === 'size'}
                onClick={() => setGroupBy('size')}
              >
                {l('Company size', 'Bolagsstorlek')}
              </RailOption>
            </RailList>
          </RailSection>
        )}

        <RailSection title={l('Sort by', 'Sortera')}>
          <RailInline>
            {(
              [
                ...(cleanUserStack.length > 0
                  ? ([['stack', ['My stack', 'Min stack']]] as [
                      EmpSort,
                      [string, string],
                    ][])
                  : []),
                ['open', ['Open ads', 'Öppna']],
                ['junior', ['Junior', 'Junior']],
                ['ads12m', ['12m ads', '12m annonser']],
                ['emp_growth', ['Team growth', 'Tillväxt']],
                ['rev_growth', ['Rev growth', 'Omsättning']],
                ['employees', ['Employees', 'Anställda']],
                ['contracts', ['Contracts', 'Kontrakt']],
                ['name', ['A–Z', 'A–Ö']],
              ] as [EmpSort, [string, string]][]
            ).map(([k, lbl]) => (
              <RailOption
                key={k}
                active={sortBy === k}
                onClick={() => setSortBy(k)}
              >
                {l(...lbl)}
              </RailOption>
            ))}
          </RailInline>
        </RailSection>

        <RailSection title={l('Filter by', 'Filtrera')}>
          <RailField label={l('Business model', 'Affärsmodell')}>
            <RailInline>
              {(
                [
                  ['', ['Any', 'Alla']],
                  ['product_or_direct', ['Direct', 'Direkt']],
                  ['consulting', ['Consulting', 'Konsult']],
                  ['staffing_recruitment', ['Staffing', 'Bemanning']],
                  ['public_sector', ['Public', 'Offentlig']],
                  ['unknown', ['Unknown', 'Okänd']],
                ] as [EmpTypeFilter, [string, string]][]
              ).map(([k, lbl]) => (
                <RailOption
                  key={k || 'all'}
                  active={typeFilter === k}
                  onClick={() => setTypeFilter(typeFilter === k ? '' : k)}
                >
                  {l(...lbl)}
                </RailOption>
              ))}
            </RailInline>
          </RailField>

          {topIndustries.length > 0 && (
            <RailField label={l('Industry', 'Bransch')}>
              <select
                className="jm-ed-select"
                value={industryFilter}
                onChange={(e) => setIndustryFilter(e.target.value)}
                aria-label={l('Filter by industry', 'Filtrera efter bransch')}
              >
                <option value="">
                  {l('All industries', 'Alla branscher')}
                </option>
                {topIndustries.map(([ind, n]) => (
                  <option key={ind} value={ind}>
                    {ind} ({n})
                  </option>
                ))}
                <option value="__unknown__">
                  {l('Unknown / not classified', 'Okänd / ej klassificerad')}
                </option>
              </select>
            </RailField>
          )}

          <RailField label={l('Size', 'Storlek')}>
            <select
              className="jm-ed-select"
              value={sizeFilter}
              onChange={(e) => setSizeFilter(e.target.value as EmpSizeFilter)}
              aria-label={l('Filter by company size', 'Filtrera efter storlek')}
            >
              <option value="">{l('All sizes', 'Alla storlekar')}</option>
              <option value="micro_1_9">
                {l('Micro (1–9)', 'Mikro (1–9)')}
              </option>
              <option value="small_10_49">
                {l('Small (10–49)', 'Små (10–49)')}
              </option>
              <option value="medium_50_249">
                {l('Medium (50–249)', 'Medelstora (50–249)')}
              </option>
              <option value="large_250_plus">
                {l('Large (250+)', 'Stora (250+)')}
              </option>
              <option value="unknown">
                {l('Size not reported', 'Storlek saknas')}
              </option>
            </select>
          </RailField>

          <RailField label={l('City', 'Ort')}>
            <select
              className="jm-ed-select"
              value={cityFilter}
              onChange={(e) => setCityFilter(e.target.value)}
              aria-label={l('Filter by city', 'Filtrera efter ort')}
            >
              <option value="">{l('All cities', 'Alla orter')}</option>
              {topCities.map(([c, n]) => (
                <option key={c} value={c}>
                  {c} ({n})
                </option>
              ))}
            </select>
          </RailField>

          <RailInline>
            <RailOption
              active={onlyOpen}
              onClick={() => {
                setOnlyOpen((v) => !v)
                setOnlyZeroOpen(false)
              }}
            >
              {l('Open positions', 'Öppna roller')}
            </RailOption>
            <RailOption
              active={onlyZeroOpen}
              onClick={() => {
                setOnlyZeroOpen((v) => !v)
                setOnlyOpen(false)
              }}
            >
              {l(
                'Previously advertised · No open roles',
                'Annonserat tidigare · Inga öppna',
              )}
            </RailOption>
            {cleanUserStack.length > 0 && (
              <RailOption
                active={onlyStackMatch}
                onClick={() => setOnlyStackMatch((v) => !v)}
              >
                {l('Matches my stack', 'Matchar min stack')}
              </RailOption>
            )}
          </RailInline>

          <details
            className="jm-ed-advanced"
            open={moreFiltersOpen}
            onToggle={(e) => setMoreFiltersOpen(e.currentTarget.open)}
          >
            <summary className="jm-ed-label">
              {l('More filters', 'Fler filter')}
            </summary>
            <RailField label={l('Observed hiring area', 'Kompetensområde')}>
              <select
                className="jm-ed-select"
                value={capabilityFilter}
                onChange={(e) => setCapabilityFilter(e.target.value)}
                aria-label={l(
                  'Filter by observed hiring area',
                  'Filtrera efter kompetensområde',
                )}
              >
                <option value="">{l('Any area', 'Alla områden')}</option>
                <option value="software_engineering">
                  {l('Software Engineering', 'Mjukvaruutveckling')}
                </option>
                <option value="data_bi">
                  {l('Data Engineering & BI', 'Data Engineering & BI')}
                </option>
                <option value="ai_ml">
                  {l('AI & Machine Learning', 'AI & Maskininlärning')}
                </option>
                <option value="cloud_devops">
                  {l('Cloud & DevOps', 'Moln & DevOps')}
                </option>
                <option value="cybersecurity">
                  {l('Cybersecurity', 'Cybersäkerhet')}
                </option>
                <option value="recurring_junior">
                  {l('Recurring Junior Hiring', 'Återkommande juniorroller')}
                </option>
              </select>
            </RailField>
            <RailInline>
              <RailOption
                active={onlyJunior}
                onClick={() => setOnlyJunior((v) => !v)}
              >
                {l('Junior history', 'Juniorhistorik')}
              </RailOption>
              <RailOption
                active={onlyGrad}
                onClick={() => setOnlyGrad((v) => !v)}
              >
                {l('Graduate / trainee', 'Nyex / trainee')}
              </RailOption>
              <RailOption
                active={onlyGrowing}
                onClick={() => setOnlyGrowing((v) => !v)}
              >
                {l('Growing team', 'Växande team')}
              </RailOption>
              <RailOption
                active={onlyRevGrowing}
                onClick={() => setOnlyRevGrowing((v) => !v)}
              >
                {l('Growing revenue', 'Växande omsättning')}
              </RailOption>
              <RailOption
                active={onlyContracts}
                onClick={() => setOnlyContracts((v) => !v)}
              >
                {l('Public contracts', 'Offentliga kontrakt')}
              </RailOption>
            </RailInline>
          </details>
        </RailSection>
      </EditorialRail>

      {isMobile ? (
        <div className="mm">
          <EmployerList
            entries={filtered}
            byOpen={sortBy === 'open'}
            rows={rows}
            query={query}
            onQuery={onQuery}
            stack={[]}
            href={jobHref}
            onOpen={onOpenAd}
            onEmployer={onSelectOrg}
            onAll={(org) => onFilterEmployerAds?.(org)}
            empty={empty}
          />
        </div>
      ) : (
        <BrickSurface
          brickGroups={brickGroups}
          chosenSet={chosenSkillSet}
          focusedGroupKey={focusedGroup}
          onOpenCard={(orgNum) => {
            if (indexFile?.employers.some((e) => e.org === orgNum)) {
              setPreviewOrg(orgNum)
            } else {
              onSelectOrg(orgNum)
            }
          }}
          onCloseCard={() => setFocusedGroup(null)}
          onFocusGroup={(k) => setFocusedGroup((cur) => (cur === k ? null : k))}
          empty={empty}
        />
      )}
      {previewOrg &&
        (() => {
          const item = indexFile?.employers.find((e) => e.org === previewOrg)
          if (!item) return null
          const empOpenRows = rows.filter(
            (r) => !r.ad.removed_at && r.ad.organisation_number === previewOrg,
          )
          return (
            <EmployerPreview
              employer={item}
              openRows={empOpenRows}
              chosenSet={chosenSkillSet}
              onClose={() => setPreviewOrg(null)}
              onOpenProfile={(orgNum) => onSelectOrg(orgNum)}
              onOpenAd={(adId) => onOpenAd(adId)}
              onFilterEmployerAds={onFilterEmployerAds}
            />
          )
        })()}
    </div>
  )
}
