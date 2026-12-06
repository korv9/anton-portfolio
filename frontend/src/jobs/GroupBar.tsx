/**
 * Separate grouping and view controls for the Jobs Ads view: List / Map switch, Group by,
 * optional Subgroup, Sort groups, and a searchable multi-select "Show groups" popover.
 * Keeps filtering (Filters sidebar) and grouping (this bar) cleanly separated.
 */
import { useEffect, useRef, useState } from 'react'
import { l } from '../i18n'
import {
  GROUP_DIMS,
  GROUP_DIM_LABELS,
  resolveGroupDim,
  resolveGroupSort,
  resolveSubgroupDim,
  selectedGroupsOf,
  type GroupDim,
  type GroupOption,
  type GroupSort,
} from './grouping'
import { LEVELS, WORKS, type Facet, type Query } from './query'
import { ALL_SWEDEN, DEFAULT_PLACE } from './scope'

const LEVEL_SHORT: Record<string, [string, string]> = {
  early_career: ['Junior (0–2 yrs)', 'Junior (0–2 år)'],
  up_to_3: ['0–3 years', '0–3 år'],
  junior: ['Says junior', 'Nämner junior'],
  not_senior: ['Not senior', 'Inte senior'],
}

const WORK_SHORT: Record<string, [string, string]> = {
  remote: ['Remote', 'Distans'],
  hybrid: ['Hybrid', 'Hybrid'],
  onsite: ['On-site', 'På plats'],
}

type Props = {
  query: Query
  onQuery: (q: Query, push?: boolean) => void
  options: GroupOption[]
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
  options,
  totalFiltered,
  totalShown,
  counts,
  filtersOpen,
  filterCount = 0,
  onToggleFilters,
}: Props) {
  const [open, setOpen] = useState(false)
  const [search, setSearch] = useState('')
  const popRef = useRef<HTMLDivElement>(null)
  const btnRef = useRef<HTMLButtonElement>(null)

  const isMap = query.view === 'map'
  const dim = resolveGroupDim(query.group)
  const sub = resolveSubgroupDim(query.sub, dim)
  const sort = resolveGroupSort(query.gsort)
  const selected = selectedGroupsOf(query.groups)
  const selectedSet = new Set(selected)

  useEffect(() => {
    if (!open) return
    const onPointer = (e: MouseEvent) => {
      if (!popRef.current?.contains(e.target as Node)) setOpen(false)
    }
    const onKey = (e: KeyboardEvent) => {
      if (e.key === 'Escape') {
        setOpen(false)
        btnRef.current?.focus()
      }
    }
    document.addEventListener('mousedown', onPointer)
    document.addEventListener('keydown', onKey)
    return () => {
      document.removeEventListener('mousedown', onPointer)
      document.removeEventListener('keydown', onKey)
    }
  }, [open])

  const setView = (view: '' | 'map') => {
    if ((query.view || '') === view) return
    onQuery({ ...query, view, ...(view === '' ? { focus: '' } : {}) }, true)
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
      },
      true,
    )
  }

  const setSubgroup = (next: string) => {
    onQuery(
      {
        ...query,
        sub: next === 'seniority' && dim !== 'seniority' ? '' : next,
      },
      true,
    )
  }

  const setSort = (next: GroupSort) => {
    onQuery({ ...query, gsort: next === 'size' ? '' : next }, true)
  }

  const toggleGroupKey = (key: string) => {
    const next = selectedSet.has(key)
      ? selected.filter((k) => k !== key)
      : [...selected, key]
    onQuery(
      {
        ...query,
        groups: next.join(','),
        focus:
          query.focus && next.length && !next.includes(query.focus)
            ? ''
            : query.focus,
      },
      true,
    )
  }

  const clearGroups = () => onQuery({ ...query, groups: '', focus: '' }, true)

  const qLower = search.trim().toLocaleLowerCase('sv')
  const visibleOptions = qLower
    ? options.filter((o) => o.label.toLocaleLowerCase('sv').includes(qLower))
    : options
  const labelByKey = new Map(options.map((o) => [o.key, o.label]))

  return (
    <div
      className="jm-controls"
      role="region"
      aria-label={l('View and grouping', 'Vy och gruppering')}
    >
      <div className="jm-controls-row">
        <div
          className="ja-seg jm-view-switch"
          role="group"
          aria-label={l('Result view', 'Resultatvy')}
        >
          <button
            type="button"
            className="ja-seg-btn"
            aria-pressed={!isMap}
            onClick={() => setView('')}
          >
            {l('List', 'Lista')}
          </button>
          <button
            type="button"
            className="ja-seg-btn"
            aria-pressed={isMap}
            onClick={() => setView('map')}
          >
            {l('Map', 'Karta')}
          </button>
        </div>

        <label className="jm-field">
          <span className="ja-label">{l('Group by', 'Gruppera efter')}</span>
          <select
            aria-label={l('Group by', 'Gruppera efter')}
            value={dim}
            onChange={(e) => setGroup(e.target.value as GroupDim)}
          >
            {GROUP_DIMS.map((d) => (
              <option key={d} value={d}>
                {l(...GROUP_DIM_LABELS[d])}
              </option>
            ))}
          </select>
        </label>

        {isMap && (
          <>
            <label className="jm-field">
              <span className="ja-label">{l('Subgroup', 'Undergrupp')}</span>
              <select
                aria-label={l('Subgroup', 'Undergrupp')}
                value={sub}
                onChange={(e) => setSubgroup(e.target.value)}
              >
                <option value="none">{l('None', 'Ingen')}</option>
                {GROUP_DIMS.filter((d) => d !== dim).map((d) => (
                  <option key={d} value={d}>
                    {l(...GROUP_DIM_LABELS[d])}
                  </option>
                ))}
              </select>
            </label>

            <label className="jm-field">
              <span className="ja-label">
                {l('Sort groups', 'Sortera grupper')}
              </span>
              <select
                aria-label={l('Sort groups', 'Sortera grupper')}
                value={sort}
                onChange={(e) => setSort(e.target.value as GroupSort)}
              >
                <option value="size">{l('Size', 'Storlek')}</option>
                <option value="name">{l('Name', 'Namn')}</option>
              </select>
            </label>

            {counts && (
              <>
                <select
                  className="jm-inline-select"
                  aria-label={l('Quick place filter', 'Snabbfilter plats')}
                  value={query.place}
                  onChange={(e) =>
                    onQuery({ ...query, place: e.target.value }, true)
                  }
                >
                  <option value="">{DEFAULT_PLACE}</option>
                  <option value={ALL_SWEDEN}>
                    {l('All of Sweden', 'Hela Sverige')}
                  </option>
                  {[...counts.place.entries()]
                    .filter(
                      ([k, n]) =>
                        n > 0 && k !== ALL_SWEDEN && k !== DEFAULT_PLACE,
                    )
                    .sort((a, b) => b[1] - a[1])
                    .slice(0, 14)
                    .map(([k, n]) => (
                      <option key={k} value={k}>
                        {k} ({n})
                      </option>
                    ))}
                </select>

                <select
                  className="jm-inline-select"
                  aria-label={l(
                    'Quick experience filter',
                    'Snabbfilter erfarenhet',
                  )}
                  value={query.level}
                  onChange={(e) =>
                    onQuery({ ...query, level: e.target.value }, true)
                  }
                >
                  <option value="">{l('Any level', 'Alla nivåer')}</option>
                  {LEVELS.map((lv) => (
                    <option key={lv} value={lv}>
                      {l(...(LEVEL_SHORT[lv] ?? [lv, lv]))} (
                      {counts.level.get(lv) ?? 0})
                    </option>
                  ))}
                </select>

                <select
                  className="jm-inline-select"
                  aria-label={l(
                    'Quick work form filter',
                    'Snabbfilter arbetsform',
                  )}
                  value={query.work}
                  onChange={(e) =>
                    onQuery({ ...query, work: e.target.value }, true)
                  }
                >
                  <option value="">
                    {l('Any work form', 'Alla arbetsformer')}
                  </option>
                  {WORKS.map((w) => (
                    <option key={w} value={w}>
                      {l(...(WORK_SHORT[w] ?? [w, w]))} (
                      {counts.work.get(w) ?? 0})
                    </option>
                  ))}
                </select>
              </>
            )}
          </>
        )}

        <div className="jm-picker" ref={popRef}>
          <button
            ref={btnRef}
            type="button"
            className="btn-quiet jm-picker-btn"
            aria-expanded={open}
            aria-controls="jm-group-picker-panel"
            onClick={() => setOpen((v) => !v)}
          >
            {l('Show groups', 'Visa grupper')}
            {selected.length > 0 && (
              <span className="ja-count"> ({selected.length})</span>
            )}
          </button>

          {open && (
            <div
              id="jm-group-picker-panel"
              className="jm-picker-panel"
              role="dialog"
              aria-label={l('Select groups to show', 'Välj grupper att visa')}
            >
              <div className="jm-picker-head">
                <input
                  type="search"
                  className="jm-picker-search"
                  value={search}
                  onChange={(e) => setSearch(e.target.value)}
                  placeholder={l('Search groups…', 'Sök grupper…')}
                  aria-label={l('Search groups', 'Sök grupper')}
                />
                {selected.length > 0 && (
                  <button
                    type="button"
                    className="btn-text"
                    onClick={clearGroups}
                  >
                    {l('Clear', 'Rensa')}
                  </button>
                )}
              </div>
              {visibleOptions.length === 0 ? (
                <p className="ja-muted jm-picker-empty">
                  {l('No matching groups.', 'Inga matchande grupper.')}
                </p>
              ) : (
                <ul className="jm-picker-list">
                  {visibleOptions.map((o) => (
                    <li key={o.key}>
                      <label className="jm-picker-item">
                        <input
                          type="checkbox"
                          checked={selectedSet.has(o.key)}
                          onChange={() => toggleGroupKey(o.key)}
                        />
                        <span className="jm-picker-name">{o.label}</span>
                        <span className="ja-count">{o.count}</span>
                      </label>
                    </li>
                  ))}
                </ul>
              )}
            </div>
          )}
        </div>

        <span className="jm-summary" aria-live="polite">
          {selected.length > 0
            ? l(
                `${totalShown} of ${totalFiltered} ads`,
                `${totalShown} av ${totalFiltered} annonser`,
              )
            : l(`${totalShown} ads`, `${totalShown} annonser`)}
        </span>

        {onToggleFilters && (
          <button
            type="button"
            className="ja-tab ja-filter-toggle jm-dock-filter-btn"
            aria-expanded={Boolean(filtersOpen)}
            aria-controls="ja-filter-panel"
            onClick={onToggleFilters}
          >
            {l('Filters', 'Filter')}
            {filterCount > 0 && (
              <span className="ja-count">({filterCount})</span>
            )}
          </button>
        )}
      </div>

      {selected.length > 0 && (
        <ul
          className="jm-active-groups"
          aria-label={l('Selected groups', 'Valda grupper')}
        >
          {selected.map((key) => (
            <li key={key}>
              <button
                type="button"
                className="jm-group-chip"
                onClick={() => toggleGroupKey(key)}
                aria-label={l(
                  `Remove group ${labelByKey.get(key) ?? key}`,
                  `Ta bort grupp ${labelByKey.get(key) ?? key}`,
                )}
              >
                {labelByKey.get(key) ?? key} <span aria-hidden="true">×</span>
              </button>
            </li>
          ))}
          <li>
            <button type="button" className="btn-text" onClick={clearGroups}>
              {l('Show all groups', 'Visa alla grupper')}
            </button>
          </li>
        </ul>
      )}
    </div>
  )
}
