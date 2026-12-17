/**
 * Employers view: floating EditorialRail on the left + grouped jobBricks wall on the right.
 * Clicking any employer brick opens its full tabbed Company Dossier with a clear Back link.
 */
import { useEffect, useMemo, useState } from 'react'
import { l } from '../i18n'
import { loaded, useJson } from '../useJson'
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
import EmployerDossier from './EmployerDossier'
import { SNI_SECTIONS } from './grouping'
import BrickSurface from './BrickSurface'
import type { BrickGroup } from './mapBricks'
import {
  orgOpenCount,
  type Employers,
  type ExpTone,
  type Organisations,
  type Signals,
} from './model'

type EmpGroup = 'activity' | 'type' | 'industry'
type EmpSort = 'open' | 'employees' | 'contracts' | 'chance' | 'name'
type EmpTypeFilter = '' | 'direct' | 'intermediary' | 'public'

type EmployerEntry = {
  num: string
  name: string
  open: number
  ads12m: number
  awards: number
  chance: number
  employees: number | null
  city: string
  intermediary: boolean
  isPublic: boolean
  insolvency: boolean
  industryCode: string
  industryLabel: string
  skills: string[]
}

type Props = {
  selectedOrg?: string
  rows: Row[]
  onSelectOrg: (orgNumber: string) => void
  onClearOrg?: () => void
  onOpenAd: (id: string) => void
  onSkill: (skill: string) => void
  onBack?: () => void
}

const fmtEmployees = (n: number) =>
  n >= 1000
    ? `${(n / 1000).toFixed(n >= 10000 ? 0 : 1)}k`
    : String(Math.round(n))

const EMP_STATE_KEY = 'jobbricks-employers-filters'

type SavedEmpState = {
  q?: string
  groupBy?: EmpGroup
  sortBy?: EmpSort
  typeFilter?: EmpTypeFilter
  cityFilter?: string
  onlyOpen?: boolean
  onlyContracts?: boolean
}

function readEmpState(): SavedEmpState {
  try {
    const raw = sessionStorage.getItem(EMP_STATE_KEY)
    return raw ? (JSON.parse(raw) as SavedEmpState) : {}
  } catch {
    return {}
  }
}

export default function EmployersView({
  selectedOrg,
  rows,
  onSelectOrg,
  onClearOrg,
  onOpenAd,
  onSkill,
  onBack,
}: Props) {
  const employersFile = loaded(
    useJson<Employers>('job-assistant/employers.json'),
  )
  const orgsFile = loaded(
    useJson<Organisations>('job-assistant/organisations.json'),
  )
  const signalsFile = loaded(useJson<Signals>('job-assistant/signals.json'))

  const initial = useMemo(readEmpState, [])
  const [q, setQ] = useState(initial.q ?? '')
  const [groupBy, setGroupBy] = useState<EmpGroup>(
    initial.groupBy ?? 'activity',
  )
  const [sortBy, setSortBy] = useState<EmpSort>(initial.sortBy ?? 'open')
  const [typeFilter, setTypeFilter] = useState<EmpTypeFilter>(
    initial.typeFilter ?? '',
  )
  const [cityFilter, setCityFilter] = useState(initial.cityFilter ?? '')
  const [onlyOpen, setOnlyOpen] = useState(Boolean(initial.onlyOpen))
  const [onlyContracts, setOnlyContracts] = useState(
    Boolean(initial.onlyContracts),
  )
  const [focusedGroup, setFocusedGroup] = useState<string | null>(null)
  const emptyChosen = useMemo(() => new Set<string>(), [])

  useEffect(() => {
    try {
      sessionStorage.setItem(
        EMP_STATE_KEY,
        JSON.stringify({
          q,
          groupBy,
          sortBy,
          typeFilter,
          cityFilter,
          onlyOpen,
          onlyContracts,
        }),
      )
    } catch {
      // ignore storage errors in private browsing
    }
  }, [q, groupBy, sortBy, typeFilter, cityFilter, onlyOpen, onlyContracts])

  const allEntries = useMemo<EmployerEntry[]>(() => {
    const map = new Map<string, EmployerEntry>()
    if (orgsFile) {
      for (const [num, o] of Object.entries(orgsFile.organisations)) {
        map.set(num, {
          num,
          name: o.name,
          open: orgOpenCount(o),
          ads12m: 0,
          awards: o.awards?.length ?? 0,
          chance: signalsFile?.employers[num]?.percent ?? 0,
          employees: null,
          city: o.hq_city ?? '',
          intermediary: Boolean(o.intermediary),
          isPublic: o.sector === 'public',
          insolvency: Boolean(o.insolvency_warning),
          industryCode: '',
          industryLabel: '',
          skills: (o.skills?.asked ?? []).slice(0, 4).map(([s]) => s),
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
          cur.employees = latestStaff
          cur.intermediary = cur.intermediary || Boolean(e.intermediary)
          cur.isPublic = cur.isPublic || e.sector === 'public'
          if (!cur.city && e.municipalities[0])
            cur.city = e.municipalities[0][0]
          if (secCode) {
            cur.industryCode = secCode
            cur.industryLabel = secLabel
          }
          if (cur.skills.length === 0 && e.features.length > 0) {
            cur.skills = e.features.slice(0, 4).map(([s]) => s)
          }
        } else {
          map.set(num, {
            num,
            name: e.name,
            open: e.open,
            ads12m: e.ads,
            awards: 0,
            chance: signalsFile?.employers[num]?.percent ?? 0,
            employees: latestStaff,
            city: e.municipalities[0]?.[0] ?? '',
            intermediary: Boolean(e.intermediary),
            isPublic: e.sector === 'public',
            insolvency: false,
            industryCode: secCode,
            industryLabel: secLabel,
            skills: e.features.slice(0, 4).map(([s]) => s),
          })
        }
      }
    }
    return [...map.values()]
  }, [orgsFile, employersFile, signalsFile])

  const topCities = useMemo(() => {
    const counts = new Map<string, number>()
    for (const e of allEntries) {
      if (e.city) counts.set(e.city, (counts.get(e.city) ?? 0) + 1)
    }
    return [...counts.entries()].sort((a, b) => b[1] - a[1]).slice(0, 16)
  }, [allEntries])

  const filtered = useMemo(() => {
    const needle = q.trim().toLowerCase()
    const list = allEntries.filter((item) => {
      if (
        needle &&
        !item.name.toLowerCase().includes(needle) &&
        !item.city.toLowerCase().includes(needle) &&
        !item.skills.some((s) => s.toLowerCase().includes(needle))
      )
        return false
      if (typeFilter === 'intermediary' && !item.intermediary) return false
      if (typeFilter === 'public' && !item.isPublic) return false
      if (typeFilter === 'direct' && (item.intermediary || item.isPublic))
        return false
      if (cityFilter && item.city !== cityFilter) return false
      if (onlyOpen && item.open === 0) return false
      if (onlyContracts && item.awards === 0) return false
      return true
    })
    return list.sort((a, b) => {
      if (sortBy === 'employees')
        return (b.employees ?? -1) - (a.employees ?? -1) || b.open - a.open
      if (sortBy === 'contracts') return b.awards - a.awards || b.open - a.open
      if (sortBy === 'chance') return b.chance - a.chance || b.open - a.open
      if (sortBy === 'name') return a.name.localeCompare(b.name, 'sv')
      return (
        b.open - a.open ||
        b.awards - a.awards ||
        b.chance - a.chance ||
        a.name.localeCompare(b.name, 'sv')
      )
    })
  }, [allEntries, q, typeFilter, cityFilter, onlyOpen, onlyContracts, sortBy])

  const brickGroups = useMemo<BrickGroup[]>(() => {
    const slice = filtered.slice(0, 600)
    const buckets = new Map<string, { label: string; items: EmployerEntry[] }>()
    const add = (key: string, label: string, item: EmployerEntry) => {
      const existing = buckets.get(key)
      if (existing) existing.items.push(item)
      else buckets.set(key, { label, items: [item] })
    }
    for (const item of slice) {
      if (groupBy === 'type') {
        if (item.intermediary)
          add(
            'intermediary',
            l('Consultancy & staffing', 'Konsult & bemanning'),
            item,
          )
        else if (item.isPublic)
          add('public', l('Public sector', 'Offentlig sektor'), item)
        else add('direct', l('Direct employers', 'Direkta arbetsgivare'), item)
      } else if (groupBy === 'industry') {
        add(
          item.industryCode || '__none__',
          item.industryLabel || l('Other / not stated', 'Övrigt / ej angivet'),
          item,
        )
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
        else if (item.awards > 0 || item.chance >= 50)
          add(
            'watch',
            l(
              'Contract winners & high signals',
              'Kontraktsvinnare & stark signal',
            ),
            item,
          )
        else
          add(
            'other',
            l('Other Swedish employers', 'Övriga arbetsgivare'),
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
          : item.open >= 3 || item.chance >= 70
            ? 'junior'
            : item.awards > 0 || item.intermediary
              ? 'mid'
              : 'none'
        const badge =
          sortBy === 'employees' && item.employees != null
            ? { num: fmtEmployees(item.employees), unit: 'emp' }
            : sortBy === 'contracts' && item.awards > 0
              ? { num: String(item.awards), unit: 'c' }
              : sortBy === 'chance' && item.chance > 0
                ? { num: String(item.chance), unit: '%' }
                : item.open > 0
                  ? { num: String(item.open), unit: 'ads' }
                  : item.employees != null
                    ? { num: fmtEmployees(item.employees), unit: 'emp' }
                    : { num: '–', unit: '' }
        const sub = [
          item.city,
          item.intermediary
            ? l('Consultancy', 'Konsult')
            : item.isPublic
              ? l('Public', 'Offentlig')
              : item.industryLabel || l('Direct', 'Direkt'),
        ]
          .filter(Boolean)
          .join(' · ')
        return {
          id: item.num,
          title: item.name,
          subtitle: sub,
          tone,
          skills: item.skills.slice(0, 3).map((s, i) => ({
            name: s,
            matched: i < 2,
          })),
          badge,
          kind: 'employer' as const,
        }
      }),
    }))
  }, [filtered, groupBy, sortBy])

  const openAdsForOrg = useMemo(
    () =>
      selectedOrg
        ? rows.filter(
            (r) => !r.ad.removed_at && r.ad.organisation_number === selectedOrg,
          )
        : [],
    [rows, selectedOrg],
  )

  const hasFilters = Boolean(
    q.trim() || typeFilter || cityFilter || onlyOpen || onlyContracts,
  )

  if (!orgsFile && !employersFile) {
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
          org={orgsFile?.organisations[selectedOrg]}
          emp={employersFile?.employers[selectedOrg]}
          employersFile={employersFile ?? undefined}
          orgsFile={orgsFile ?? undefined}
          signal={signalsFile?.employers[selectedOrg]}
          openAds={openAdsForOrg}
          allRows={rows}
          onOpenAd={onOpenAd}
          onSelectOrg={onSelectOrg}
          onSkill={onSkill}
          onBack={onClearOrg ?? onBack}
        />
      </div>
    )
  }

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
        onReset={
          hasFilters
            ? () => {
                setQ('')
                setTypeFilter('')
                setCityFilter('')
                setOnlyOpen(false)
                setOnlyContracts(false)
              }
            : undefined
        }
      >
        <RailLegend
          items={[
            {
              tone: 'junior',
              label: l('3+ open / 70%+ signal', '3+ öppna / 70%+ signal'),
            },
            {
              tone: 'mid',
              label: l(
                'Consultancy or TED contracts',
                'Konsult eller TED-kontrakt',
              ),
            },
            {
              tone: 'senior',
              label: l('Insolvency warning', 'Obeståndsvarning'),
            },
            {
              tone: 'none',
              label: l('Other employers', 'Övriga bolag'),
            },
          ]}
        />

        <RailField label={l('Search', 'Sök')}>
          <input
            type="search"
            className="jm-ed-select"
            value={q}
            onChange={(e) => {
              setQ(e.target.value)
            }}
            placeholder={l('Company, city, tech…', 'Bolag, stad, teknik…')}
            aria-label={l('Search employer', 'Sök arbetsgivare')}
          />
        </RailField>

        <RailSection title={l('Group by', 'Gruppera')}>
          <RailList>
            <RailOption
              large
              active={groupBy === 'activity'}
              onClick={() => setGroupBy('activity')}
            >
              {l('Hiring activity', 'Rekryteringsaktivitet')}
            </RailOption>
            <RailOption
              large
              active={groupBy === 'type'}
              onClick={() => setGroupBy('type')}
            >
              {l('Employer type', 'Arbetsgivartyp')}
            </RailOption>
            <RailOption
              large
              active={groupBy === 'industry'}
              onClick={() => setGroupBy('industry')}
            >
              {l('Industry', 'Bransch')}
            </RailOption>
          </RailList>
        </RailSection>

        <RailSection title={l('Sort by', 'Sortera')}>
          <RailInline>
            {(
              [
                ['open', ['Open ads', 'Öppna']],
                ['employees', ['Employees', 'Anställda']],
                ['contracts', ['Contracts', 'Kontrakt']],
                ['chance', ['Signal %', 'Signal %']],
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
          <RailField label={l('Type', 'Typ')}>
            <RailInline>
              {(
                [
                  ['', ['Any', 'Alla']],
                  ['direct', ['Direct', 'Direkt']],
                  ['intermediary', ['Consultancy', 'Konsult']],
                  ['public', ['Public', 'Offentlig']],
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
              onClick={() => setOnlyOpen((v) => !v)}
            >
              {l('Has open ads', 'Har öppna annonser')}
            </RailOption>
            <RailOption
              active={onlyContracts}
              onClick={() => setOnlyContracts((v) => !v)}
            >
              {l('Won contracts', 'Vunnit kontrakt')}
            </RailOption>
          </RailInline>
        </RailSection>
      </EditorialRail>

      <BrickSurface
        brickGroups={brickGroups}
        chosenSet={emptyChosen}
        focusedGroupKey={focusedGroup}
        onOpenCard={(orgNum) => onSelectOrg(orgNum)}
        onCloseCard={() => setFocusedGroup(null)}
        onFocusGroup={(k) => setFocusedGroup((cur) => (cur === k ? null : k))}
        empty={l(
          'No employer matches your filters.',
          'Inget bolag matchar filtren.',
        )}
      />
    </div>
  )
}
