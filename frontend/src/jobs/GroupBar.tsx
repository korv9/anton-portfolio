/**
 * Airy, borderless editorial left-rail controls for the Jobs Map view — matching Overview's
 * clean typographic aesthetic (GROUP BY / FILTER BY) floating directly over #1a1512.
 */
import { useMemo, useState } from 'react'
import { l } from '../i18n'
import { RailLegend, type LegendItem } from './EditorialRail'
import {
  GROUP_DIMS,
  GROUP_DIM_LABELS,
  resolveGroupDim,
  resolveSubgroupDim,
  type GroupDim,
  type GroupOption,
} from './grouping'
import { num } from './labels'
import { CONTRACT_GROUP_DIMS, EMPLOYER_GROUP_DIMS } from './mapBricks'
import {
  LEVELS,
  levelsOf,
  WORKS,
  type Facet,
  type MapMode,
  type Query,
} from './query'
import { useSearchText } from './useSearchText'
import { ROLE_KEYS, roleName, rolesOf } from './roles'
import { ALL_SWEDEN } from './scope'
import { stackOf } from './stack'

export const LEVEL_SHORT: Record<string, [string, string]> = {
  junior_0_1: ['Junior (0–1)', 'Junior (0–1 år)'],
  early_career: ['Junior (0–2)', 'Junior (0–2 år)'],
  up_to_3: ['0–3 yrs', '0–3 år'],
  junior: ['Says junior', 'Nämner junior'],
  not_senior: ['Not senior', 'Inte senior'],
  mid: ['Mid (2–4)', 'Medel (2–4 år)'],
  senior: ['Senior (5+)', 'Senior (5+ år)'],
  student: ['Student', 'Student'],
  unspecified: ['Not specified', 'Ej angivet'],
}

export const WORK_SHORT: Record<string, [string, string]> = {
  remote: ['Remote', 'Distans'],
  hybrid: ['Hybrid', 'Hybrid'],
  onsite: ['On-site', 'På plats'],
}

const DIM_ORDER: GroupDim[] = [
  'role',
  'seniority',
  'contract',
  'industry',
  'employer',
  'employer_type',
]

type Props = {
  query: Query
  onQuery: (q: Query, push?: boolean) => void
  options: GroupOption[]
  industryOptions?: GroupOption[]
  totalFiltered: number
  totalShown: number
  counts?: Record<Facet, Map<string, number>>
  filtersOpen?: boolean
  filterCount?: number
  onToggleFilters?: () => void
}

export default function GroupBar({
  query,
  onQuery,
  industryOptions = [],
  totalFiltered,
  totalShown,
  counts,
}: Props) {
  const [collapsed, setCollapsed] = useState(() =>
    typeof window !== 'undefined'
      ? window.matchMedia('(max-width: 959px)').matches
      : false,
  )
  const [showAllSkills, setShowAllSkills] = useState(false)

  const mapMode: MapMode =
    query.map === 'contracts'
      ? 'contracts'
      : query.map === 'employers'
        ? 'employers'
        : 'ads'
  const dim = resolveGroupDim(query.group)
  const sub = resolveSubgroupDim(query.sub, dim)
  const activeContractDim = CONTRACT_GROUP_DIMS.some(
    (d) => d.key === query.group,
  )
    ? query.group
    : 'industry'
  const activeEmployerDim = EMPLOYER_GROUP_DIMS.some(
    (d) => d.key === query.group,
  )
    ? query.group
    : 'industry'
  const activeSkills = useMemo(() => stackOf(query.skill), [query.skill])
  const activeSkillSet = useMemo(() => new Set(activeSkills), [activeSkills])

  const allSkills = useMemo(() => {
    if (!counts?.skill) return []
    return [...counts.skill.entries()]
      .filter(([, n]) => n > 0)
      .sort((a, b) => b[1] - a[1] || a[0].localeCompare(b[0]))
      .map(([k]) => k)
  }, [counts])

  const visibleSkills = showAllSkills ? allSkills : allSkills.slice(0, 18)

  const [searchInput, setSearchInput] = useSearchText(query.q, (q) =>
    onQuery({ ...query, q, focus: '' }, false),
  )

  const topPlaces = useMemo(() => {
    if (!counts?.place) return []
    return [...counts.place.entries()]
      .filter(([k, n]) => n > 0 && k !== ALL_SWEDEN)
      .sort((a, b) => b[1] - a[1])
      .slice(0, 14)
  }, [counts])

  const setMapMode = (next: MapMode) => {
    onQuery(
      {
        ...query,
        map: next === 'ads' ? '' : next,
        group: '',
        sub: '',
        groups: '',
        focus: '',
        sort: '',
        gsort: '',
      },
      true,
    )
  }

  const setGroup = (next: GroupDim) => {
    const nextSub =
      sub === next ? 'none' : query.sub === next ? 'none' : query.sub
    onQuery(
      {
        ...query,
        group: next === 'industry' ? '' : next,
        sub: nextSub,
        groups: '',
        focus: '',
        sort: '',
        gsort: '',
      },
      true,
    )
  }

  const toggleSkill = (skill: string) => {
    const next = activeSkillSet.has(skill)
      ? activeSkills.filter((s) => s !== skill)
      : [...activeSkills, skill]
    onQuery({ ...query, skill: next.join(',') }, true)
  }

  const hasFilters = Boolean(
    query.q.trim() ||
    query.role ||
    query.industry ||
    (query.place && query.place !== ALL_SWEDEN) ||
    query.level ||
    query.work ||
    query.skill ||
    query.graduate ||
    query.no_clearance ||
    query.has_contract ||
    query.source ||
    query.org ||
    query.q,
  )

  const resetFilters = () => {
    onQuery(
      {
        ...query,
        role: '',
        industry: '',
        place: '',
        level: '',
        work: '',
        skill: '',
        graduate: '',
        no_clearance: '',
        has_contract: '',
        source: '',
        org: '',
        q: '',
        groups: '',
        focus: '',
        sort: '',
        gsort: '',
      },
      true,
    )
  }

  if (collapsed) {
    return (
      <div className="jm-editorial-collapsed">
        <button
          type="button"
          className="jm-ed-word jm-ed-word-strong"
          onClick={() => setCollapsed(false)}
          aria-expanded="false"
        >
          {l('Filters', 'Filter')}
        </button>
      </div>
    )
  }

  const legendItems: LegendItem[] =
    mapMode === 'contracts'
      ? [
          {
            tone: 'junior',
            label: l('Verified hiring link', 'Verifierad anställningskoppling'),
          },
          {
            tone: 'mid',
            label: l('Contract award (TED)', 'Tilldelat kontrakt (TED)'),
          },
          {
            tone: 'none',
            label: l('Other / older', 'Övrigt / äldre'),
          },
        ]
      : [
          { tone: 'junior', label: l('Junior / New grad', 'Junior / Nyex') },
          { tone: 'mid', label: l('Mid-level (3–4y)', 'Medel (3–4 år)') },
          { tone: 'senior', label: l('Senior (5+y)', 'Senior (5+ år)') },
          { tone: 'none', label: l('Not specified', 'Ej angivet') },
        ]

  return (
    <aside
      className="jm-editorial-rail"
      aria-label={l('Map grouping and filters', 'Gruppering och filter')}
    >
      <div className="jm-ed-section">
        <div className="jm-ed-head-row">
          <h2 className="jm-ed-heading">{l('Map', 'Karta')}</h2>
          <button
            type="button"
            className="jm-ed-hide"
            onClick={() => setCollapsed(true)}
            aria-expanded="true"
            aria-label={l('Hide controls', 'Dölj kontroller')}
          >
            {l('Hide', 'Dölj')}
          </button>
        </div>
        <div
          className="jm-ed-inline"
          role="group"
          aria-label={l('Map view', 'Kartvy')}
        >
          {(
            [
              ['ads', ['Ads', 'Annonser']],
              ['contracts', ['Contracts', 'Kontrakt']],
            ] as [MapMode, [string, string]][]
          ).map(([mode, label]) => {
            const active = mapMode === mode
            return (
              <button
                key={mode}
                type="button"
                aria-pressed={active}
                className={active ? 'jm-ed-word is-active' : 'jm-ed-word'}
                onClick={() => setMapMode(mode)}
              >
                {l(...label)}
              </button>
            )
          })}
        </div>
        <RailLegend items={legendItems} />
        <div className="jm-ed-group">
          <span className="jm-ed-label">{l('Search', 'Sök')}</span>
          <input
            type="search"
            className="jm-ed-select"
            value={searchInput}
            onChange={(e) => setSearchInput(e.target.value)}
            placeholder={
              mapMode === 'contracts'
                ? l(
                    'Contract, supplier, buyer…',
                    'Kontrakt, leverantör, köpare…',
                  )
                : mapMode === 'employers'
                  ? l('Company, city, tech…', 'Bolag, stad, teknik…')
                  : l('Title, company, tech…', 'Titel, bolag, teknik…')
            }
            aria-label={l('Search map', 'Sök på kartan')}
          />
        </div>
      </div>

      <div className="jm-ed-section">
        <h2 className="jm-ed-heading">{l('Group by', 'Gruppera')}</h2>
        <div
          className="jm-ed-list"
          role="group"
          aria-label={l('Group by', 'Gruppera efter')}
        >
          {mapMode === 'ads'
            ? DIM_ORDER.filter((d) => GROUP_DIMS.includes(d)).map((d) => {
                const active = dim === d
                return (
                  <button
                    key={d}
                    type="button"
                    aria-pressed={active}
                    className={active ? 'jm-ed-item is-active' : 'jm-ed-item'}
                    onClick={() => setGroup(d)}
                  >
                    {l(...GROUP_DIM_LABELS[d])}
                  </button>
                )
              })
            : mapMode === 'contracts'
              ? CONTRACT_GROUP_DIMS.map((d) => {
                  const active = activeContractDim === d.key
                  return (
                    <button
                      key={d.key}
                      type="button"
                      aria-pressed={active}
                      className={active ? 'jm-ed-item is-active' : 'jm-ed-item'}
                      onClick={() =>
                        onQuery(
                          {
                            ...query,
                            group: d.key === 'industry' ? '' : d.key,
                            focus: '',
                          },
                          true,
                        )
                      }
                    >
                      {l(...d.label)}
                    </button>
                  )
                })
              : EMPLOYER_GROUP_DIMS.map((d) => {
                  const active = activeEmployerDim === d.key
                  return (
                    <button
                      key={d.key}
                      type="button"
                      aria-pressed={active}
                      className={active ? 'jm-ed-item is-active' : 'jm-ed-item'}
                      onClick={() =>
                        onQuery(
                          {
                            ...query,
                            group: d.key === 'industry' ? '' : d.key,
                            focus: '',
                          },
                          true,
                        )
                      }
                    >
                      {l(...d.label)}
                    </button>
                  )
                })}
        </div>
      </div>

      <div className="jm-ed-section">
        <h2 className="jm-ed-heading">{l('Sort by', 'Sortera')}</h2>
        <div
          className="jm-ed-inline"
          role="group"
          aria-label={l('Sort by', 'Sortera efter')}
        >
          <button
            type="button"
            aria-pressed={!query.sort && !query.gsort}
            className={
              !query.sort && !query.gsort
                ? 'jm-ed-word is-active'
                : 'jm-ed-word'
            }
            onClick={() => onQuery({ ...query, sort: '', gsort: '' }, true)}
          >
            {l('Size', 'Storlek')}
          </button>
          <button
            type="button"
            aria-pressed={query.sort === 'deadline'}
            className={
              query.sort === 'deadline' ? 'jm-ed-word is-active' : 'jm-ed-word'
            }
            onClick={() =>
              onQuery(
                { ...query, sort: query.sort === 'deadline' ? '' : 'deadline' },
                true,
              )
            }
          >
            {mapMode === 'contracts'
              ? l('Value', 'Värde')
              : mapMode === 'employers'
                ? l('Employees', 'Anställda')
                : l('End date', 'Slutdatum')}
          </button>
          <button
            type="button"
            aria-pressed={query.sort === 'published'}
            className={
              query.sort === 'published' ? 'jm-ed-word is-active' : 'jm-ed-word'
            }
            onClick={() =>
              onQuery(
                {
                  ...query,
                  sort: query.sort === 'published' ? '' : 'published',
                },
                true,
              )
            }
          >
            {mapMode === 'contracts'
              ? l('Newest', 'Nyast')
              : mapMode === 'employers'
                ? l('Contracts', 'Kontrakt')
                : l('Upload date', 'Publicerad')}
          </button>
          <button
            type="button"
            aria-pressed={query.gsort === 'name'}
            className={
              query.gsort === 'name' ? 'jm-ed-word is-active' : 'jm-ed-word'
            }
            onClick={() =>
              onQuery(
                { ...query, gsort: query.gsort === 'name' ? '' : 'name' },
                true,
              )
            }
          >
            {l('A–Z', 'A–Ö')}
          </button>
        </div>
      </div>

      <div className="jm-ed-section">
        <h2 className="jm-ed-heading">{l('Filter by', 'Filtrera')}</h2>

        <div className="jm-ed-group">
          <span className="jm-ed-label">{l('Role', 'Roll')}</span>
          <select
            className="jm-ed-select"
            aria-label={l('Filter by role', 'Filtrera efter roll')}
            value={query.role}
            onChange={(e) =>
              onQuery({ ...query, role: e.target.value, focus: '' }, true)
            }
          >
            <option value="">{l('Every role', 'Alla roller')}</option>
            {query.role.includes(',') && (
              <option value={query.role}>
                {rolesOf(query.role).map(roleName).join(', ')}
              </option>
            )}
            {ROLE_KEYS.map((k) => {
              const n = counts?.role.get(k) ?? 0
              return (
                <option key={k} value={k}>
                  {roleName(k)}
                  {counts ? ` (${n})` : ''}
                </option>
              )
            })}
          </select>
        </div>

        {industryOptions.length > 0 && (
          <div className="jm-ed-group">
            <span className="jm-ed-label">{l('Industry', 'Bransch')}</span>
            <select
              className="jm-ed-select"
              aria-label={l('Filter by industry', 'Filtrera efter bransch')}
              value={query.industry}
              onChange={(e) =>
                onQuery({ ...query, industry: e.target.value, focus: '' }, true)
              }
            >
              <option value="">{l('Every industry', 'Alla branscher')}</option>
              {industryOptions.map((opt) => (
                <option key={opt.key} value={opt.key}>
                  {opt.label} ({opt.count})
                </option>
              ))}
            </select>
          </div>
        )}

        <div className="jm-ed-group">
          <span className="jm-ed-label">{l('Place', 'Plats')}</span>
          <select
            className="jm-ed-select"
            aria-label={l('Filter by place', 'Filtrera efter plats')}
            value={query.place === ALL_SWEDEN ? '' : query.place}
            onChange={(e) =>
              onQuery({ ...query, place: e.target.value, focus: '' }, true)
            }
          >
            <option value="">{l('All of Sweden', 'Hela Sverige')}</option>
            {topPlaces.map(([k, n]) => (
              <option key={k} value={k}>
                {k} ({n})
              </option>
            ))}
          </select>
        </div>

        {mapMode === 'ads' && (
          <>
            <div className="jm-ed-group">
              <span className="jm-ed-label">
                {l('Seniority', 'Senioritet')}
              </span>
              <div className="jm-ed-inline">
                <button
                  type="button"
                  aria-pressed={!query.level}
                  className={
                    !query.level ? 'jm-ed-word is-active' : 'jm-ed-word'
                  }
                  onClick={() => onQuery({ ...query, level: '' }, true)}
                >
                  {l('Any', 'Alla')}
                </button>
                {LEVELS.map((lv) => {
                  const active = levelsOf(query.level).includes(lv)
                  return (
                    <button
                      key={lv}
                      type="button"
                      aria-pressed={active}
                      className={active ? 'jm-ed-word is-active' : 'jm-ed-word'}
                      onClick={() =>
                        onQuery({ ...query, level: active ? '' : lv }, true)
                      }
                    >
                      {l(...LEVEL_SHORT[lv])}
                    </button>
                  )
                })}
              </div>
            </div>

            <div className="jm-ed-group">
              <span className="jm-ed-label">
                {l('Work form', 'Arbetsform')}
              </span>
              <div className="jm-ed-inline">
                <button
                  type="button"
                  aria-pressed={!query.work}
                  className={
                    !query.work ? 'jm-ed-word is-active' : 'jm-ed-word'
                  }
                  onClick={() => onQuery({ ...query, work: '' }, true)}
                >
                  {l('Any', 'Alla')}
                </button>
                {WORKS.map((w) => {
                  const active = query.work === w
                  return (
                    <button
                      key={w}
                      type="button"
                      aria-pressed={active}
                      className={active ? 'jm-ed-word is-active' : 'jm-ed-word'}
                      onClick={() =>
                        onQuery({ ...query, work: active ? '' : w }, true)
                      }
                    >
                      {l(...WORK_SHORT[w])}
                    </button>
                  )
                })}
              </div>
            </div>

            <div className="jm-ed-group">
              <div className="jm-ed-inline">
                <button
                  type="button"
                  aria-pressed={query.has_contract === '1'}
                  className={
                    query.has_contract === '1'
                      ? 'jm-ed-word is-active'
                      : 'jm-ed-word'
                  }
                  onClick={() =>
                    onQuery(
                      {
                        ...query,
                        has_contract: query.has_contract === '1' ? '' : '1',
                        focus: '',
                      },
                      true,
                    )
                  }
                >
                  {l('Won public contract', 'Vunnit offentligt kontrakt')}
                </button>
                <button
                  type="button"
                  aria-pressed={query.graduate === '1'}
                  className={
                    query.graduate === '1'
                      ? 'jm-ed-word is-active'
                      : 'jm-ed-word'
                  }
                  onClick={() =>
                    onQuery(
                      {
                        ...query,
                        graduate: query.graduate === '1' ? '' : '1',
                      },
                      true,
                    )
                  }
                >
                  {l('Open to new graduates', 'Öppet för nyexade')}
                </button>
                <button
                  type="button"
                  aria-pressed={query.no_clearance === '1'}
                  className={
                    query.no_clearance === '1'
                      ? 'jm-ed-word is-active'
                      : 'jm-ed-word'
                  }
                  onClick={() =>
                    onQuery(
                      {
                        ...query,
                        no_clearance: query.no_clearance === '1' ? '' : '1',
                      },
                      true,
                    )
                  }
                >
                  {l('No security clearance', 'Utan säkerhetsprövning')}
                </button>
              </div>
            </div>
          </>
        )}

        {allSkills.length > 0 && (
          <div className="jm-ed-group">
            <span className="jm-ed-label">{l('Technology', 'Teknik')}</span>
            <div className="jm-ed-inline">
              {visibleSkills.map((skill) => {
                const active = activeSkillSet.has(skill)
                return (
                  <button
                    key={skill}
                    type="button"
                    aria-pressed={active}
                    className={active ? 'jm-ed-word is-active' : 'jm-ed-word'}
                    onClick={() => toggleSkill(skill)}
                  >
                    {skill}
                  </button>
                )
              })}
            </div>
            {allSkills.length > 18 && (
              <button
                type="button"
                className="jm-ed-collapse"
                onClick={() => setShowAllSkills((v) => !v)}
              >
                {showAllSkills
                  ? l('Show fewer', 'Visa färre')
                  : l(
                      `Show all (${allSkills.length})`,
                      `Visa alla (${allSkills.length})`,
                    )}
              </button>
            )}
          </div>
        )}
      </div>

      <div className="jm-ed-footer">
        <span className="jm-ed-count">
          {num(totalShown === totalFiltered ? totalFiltered : totalShown)}{' '}
          {mapMode === 'contracts'
            ? l('contracts', 'kontrakt')
            : mapMode === 'employers'
              ? l('employers', 'arbetsgivare')
              : l('ads', 'annonser')}
        </span>
        <div className="jm-ed-footer-links">
          {hasFilters && (
            <button type="button" className="jm-ed-link" onClick={resetFilters}>
              {l('Reset', 'Nollställ')}
            </button>
          )}
          <button
            type="button"
            className="jm-ed-link"
            onClick={() => onQuery({ ...query, view: '', focus: '' }, true)}
          >
            {l('List view →', 'Listvy →')}
          </button>
        </div>
      </div>
    </aside>
  )
}
