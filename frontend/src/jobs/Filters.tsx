/**
 * The list/view tabs (All, Saved, Applied, Closed, Watch employers, Job market, Status), the
 * Filters toggle tab, and the unified sidebar FilterControls (seniority, work form, employer type,
 * security clearance, and required technologies).
 */
import { l } from '../i18n'
import { stackOf } from './stack'
import {
  DEFAULT_QUERY,
  FACETS,
  HIRES,
  LEVELS,
  WORKS,
  isFiltered,
  type Facet,
  type List,
  type Query,
} from './query'

const LIST_NAMES: Record<List, [string, string]> = {
  saved: ['Saved', 'Sparade'],
  applied: ['Applied', 'Sökta'],
  closed: ['Closed', 'Stängda'],
  all: ['All', 'Alla'],
}
type Names = Record<string, [string, string]>
const NAMES: Record<
  Facet,
  { label: [string, string]; any: [string, string]; options?: Names }
> = {
  skill: {
    label: ['Technology', 'Teknik'],
    any: ['Any technology', 'Alla tekniker'],
  },
  hire: {
    label: ['Employer', 'Arbetsgivare'],
    any: ['Any employer', 'Alla arbetsgivare'],
    options: {
      direct: [
        'Not known as a consultancy or staffing firm',
        'Inte känd som konsult eller bemanning',
      ],
      intermediary: ['Consultancy or staffing firm', 'Konsult eller bemanning'],
    },
  },
  place: { label: ['Place', 'Ort'], any: ['', ''] },
  role: { label: ['Role', 'Roll'], any: ['', ''] },
  work: {
    label: ['Work form', 'Arbetsform'],
    any: ['Any', 'Alla'],
    options: {
      remote: ['Fully remote', 'Helt på distans'],
      hybrid: ['Hybrid', 'Hybrid'],
      onsite: ['On-site', 'På plats'],
    },
  },
  no_clearance: {
    label: ['No security clearance', 'Utan säkerhetsprövning'],
    any: ['Any', 'Alla'],
  },
  level: {
    label: ['Experience', 'Erfarenhetskrav'],
    any: ['Any level', 'Alla nivåer'],
    options: {
      early_career: ['Junior (0–2 yrs)', 'Junior (0–2 år)'],
      junior: ['Says junior', 'Nämner junior'],
      not_senior: ['Not senior', 'Inte senior'],
    },
  },
}
const optionName = (f: Facet, v: string) =>
  l(...(NAMES[f].options?.[v] ?? [v, v]))

export type Tab =
  '' | 'overview' | 'employers' | 'upcoming' | 'market' | 'profile'

export function activeFilterCount(query: Query): number {
  const selects = FACETS.filter(
    (f) =>
      f !== 'skill' && f !== 'place' && f !== 'role' && f !== 'no_clearance',
  )
  return (
    selects.filter((f) => query[f] !== DEFAULT_QUERY[f]).length +
    stackOf(query.skill).length +
    stackOf(query.stack).length +
    (query.role ? 1 : 0) +
    (query.place ? 1 : 0) +
    (query.no_clearance ? 1 : 0)
  )
}

type TabsProps = {
  query: Query
  onQuery: (q: Query, push?: boolean) => void
  lists: Record<List, number>
  tab: Tab
  onTab: (tab: Tab) => void
  orgName?: string
  showFilterTab?: boolean
  filtersOpen?: boolean
  onToggleFilters?: () => void
  filterCount?: number
}

/** Active scope chips (saved/applied list or employer filter) rendered in the sub-bar. */
export default function Filters({ query, onQuery, tab, orgName }: TabsProps) {
  if (tab || (query.list === 'all' && !query.org)) return null
  return (
    <div className="ja-lists">
      {query.list !== 'all' && (
        <p className="ja-org-filter">
          <span className="ja-label">{l(...LIST_NAMES[query.list])}</span>{' '}
          <button
            type="button"
            className="btn-text"
            onClick={() => onQuery({ ...query, list: 'all' }, true)}
          >
            {l('All ads', 'Alla annonser')} <span aria-hidden="true">×</span>
          </button>
        </p>
      )}
      {query.org && (
        <p className="ja-org-filter">
          <span className="ja-label">{l('Employer', 'Arbetsgivare')}</span>{' '}
          <button
            type="button"
            className="btn-text"
            aria-label={l(`Remove ${orgName}`, `Ta bort ${orgName}`)}
            onClick={() => onQuery({ ...query, org: '' }, true)}
          >
            {orgName} <span aria-hidden="true">×</span>
          </button>
        </p>
      )}
    </div>
  )
}

type ControlsProps = {
  query: Query
  onQuery: (q: Query, push?: boolean) => void
  counts: Record<Facet, Map<string, number>>
}

/** Unified sidebar filter controls: experience, work form, employer, clearance, required tech. */
export function FilterControls({ query, onQuery, counts }: ControlsProps) {
  const set = (f: Facet, v: string) => onQuery({ ...query, [f]: v }, true)
  const selects = FACETS.filter(
    (f) =>
      f !== 'skill' && f !== 'place' && f !== 'role' && f !== 'no_clearance',
  )
  const chosen = stackOf(query.skill)
  const toggle = (s: string) =>
    set(
      'skill',
      (chosen.includes(s)
        ? chosen.filter((c) => c !== s)
        : [...chosen, s]
      ).join(','),
    )
  const techs = [...counts.skill]
    .filter(([s, n]) => n > 0 || chosen.includes(s))
    .sort((a, b) => b[1] - a[1] || a[0].localeCompare(b[0], 'sv'))

  return (
    <div className="ja-filter-stack">
      {selects.map((f) => {
        const c = counts[f]
        const values =
          f === 'level' ? [...LEVELS] : f === 'hire' ? [...HIRES] : [...WORKS]
        return (
          <label key={f}>
            <span className="ja-label">{l(...NAMES[f].label)}</span>
            <select value={query[f]} onChange={(e) => set(f, e.target.value)}>
              <option value="">{l(...NAMES[f].any)}</option>
              {values.map((v) => (
                <option
                  key={v}
                  value={v}
                  disabled={!c.get(v) && query[f] !== v}
                >
                  {optionName(f, v)} ({c.get(v) ?? 0})
                </option>
              ))}
            </select>
          </label>
        )
      })}
      <label className="ja-check ja-filter-check">
        <input
          type="checkbox"
          checked={query.no_clearance === '1'}
          onChange={(e) => set('no_clearance', e.target.checked ? '1' : '')}
        />
        <span>
          {l(...NAMES.no_clearance.label)}{' '}
          <span className="ja-count">
            ({counts.no_clearance.get('1') ?? 0})
          </span>
        </span>
      </label>
      {techs.length > 0 && (
        <fieldset className="ja-techs">
          <legend className="ja-label">
            {l('Required technologies', 'Krav på teknik')}
            {chosen.length > 0 && ` (${chosen.length})`}
          </legend>
          <ul className="ja-tags">
            {techs.map(([s, n]) => (
              <li key={s}>
                <button
                  type="button"
                  aria-pressed={chosen.includes(s)}
                  onClick={() => toggle(s)}
                >
                  {s} <span className="ja-count">{n}</span>
                </button>
              </li>
            ))}
          </ul>
          {chosen.length > 0 && (
            <button
              type="button"
              className="btn-text"
              onClick={() => set('skill', '')}
            >
              {l('Clear technologies', 'Rensa tekniker')}
            </button>
          )}
        </fieldset>
      )}
      {isFiltered(query) && (
        <button
          type="button"
          className="btn-text"
          onClick={() =>
            onQuery(
              {
                ...DEFAULT_QUERY,
                list: query.list,
                role: query.role,
                place: query.place,
                stack: query.stack,
              },
              true,
            )
          }
        >
          {l('Clear search and filters', 'Rensa sökning och filter')}
        </button>
      )}
    </div>
  )
}
