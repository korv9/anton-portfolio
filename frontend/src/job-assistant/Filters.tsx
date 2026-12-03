/**
 * The list tabs with their counts (good fit, saved, applied, closed, all), the market tab, How it
 * works, and a
 * Filters disclosure with place, role and seniority, each option with the ads it would leave. Every
 * technology the open ads name is a toggle above the list; the ads shown name all the pressed ones.
 */
import { l } from '../i18n'
import { stackOf } from './stack'
import { ROLE_NAMES } from './model'
import {
  DEFAULT_QUERY,
  FACETS,
  HIRES,
  LEVELS,
  LISTS,
  isFiltered,
  type Facet,
  type List,
  type Query,
} from './query'

const LIST_NAMES: Record<List, [string, string]> = {
  good: ['Good fit', 'Passar bra'],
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
  place: {
    label: ['Place', 'Ort'],
    any: ['Anywhere', 'Alla orter'],
    options: { remote: ['Remote mentioned', 'Distans nämns'] },
  },
  role: {
    label: ['Role', 'Roll'],
    any: ['Any role', 'Alla roller'],
    options: ROLE_NAMES,
  },
  level: {
    label: ['Seniority', 'Senioritet'],
    any: ['Any level', 'Alla nivåer'],
    options: {
      junior: ['Says junior', 'Nämner junior'],
      not_senior: ['Not senior', 'Inte senior'],
    },
  },
}
const optionName = (f: Facet, v: string) =>
  l(...(NAMES[f].options?.[v] ?? [v, v]))

type Props = {
  query: Query
  onQuery: (q: Query, push?: boolean) => void
  lists: Record<List, number>
  counts: Record<Facet, Map<string, number>>
  /** The upcoming, market or How it works tab is open, so no list is pressed. */
  tab: Tab
  onTab: (tab: Tab) => void
  /** The employer the board is filtered on (`org`), by name. */
  orgName?: string
}
export type Tab = '' | 'upcoming' | 'market' | 'about'
const TABS: [Exclude<Tab, ''>, [string, string]][] = [
  ['upcoming', ['Upcoming roles', 'Kommande roller']],
  ['market', ['Job market', 'Arbetsmarknaden']],
]

export default function Filters({
  query,
  onQuery,
  lists,
  counts,
  tab,
  onTab,
  orgName,
}: Props) {
  const set = (f: Facet, v: string) => onQuery({ ...query, [f]: v }, true)
  const selects = FACETS.filter((f) => f !== 'skill')
  const active = selects.filter((f) => query[f] !== DEFAULT_QUERY[f]).length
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
    <div className="ja-lists">
      <nav aria-label={l('Lists', 'Listor')}>
        {LISTS.map((list) => (
          <button
            key={list}
            type="button"
            className="ja-tab"
            aria-pressed={!tab && query.list === list}
            onClick={() => onQuery({ ...query, list }, true)}
          >
            {l(...LIST_NAMES[list])}{' '}
            <span className="ja-count" key={lists[list]}>
              {lists[list].toLocaleString()}
            </span>
          </button>
        ))}
        {TABS.map(([t, name]) => (
          <button
            key={t}
            type="button"
            className="ja-tab"
            aria-pressed={tab === t}
            onClick={() => onTab(t)}
          >
            {l(...name)}
          </button>
        ))}
      </nav>
      {!tab && query.org && (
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
      {!tab && techs.length > 0 && (
        <fieldset className="ja-techs">
          <legend className="ja-label">
            {l('Technology', 'Teknik')}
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
      {!tab && (
        <details className="ja-filters" open={active > 0 || undefined}>
          <summary className="ja-label">
            {l('Filters', 'Filter')}
            {active > 0 && ` (${active})`}
          </summary>
          <div>
            {selects.map((f) => {
              const c = counts[f]
              const values =
                f === 'level'
                  ? [...LEVELS]
                  : f === 'hire'
                    ? [...HIRES]
                    : [
                        ...(f === 'place' && c.has('remote') ? ['remote'] : []),
                        ...[...c]
                          .filter(([v]) => v !== 'remote')
                          .sort(
                            (a, b) =>
                              b[1] - a[1] || a[0].localeCompare(b[0], 'sv'),
                          )
                          .map(([v]) => v),
                      ]
              return (
                <label key={f}>
                  <span>{l(...NAMES[f].label)}</span>
                  <select
                    value={query[f]}
                    onChange={(e) => set(f, e.target.value)}
                  >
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
            {isFiltered(query) && (
              <button
                type="button"
                className="btn-text"
                onClick={() =>
                  onQuery({ ...DEFAULT_QUERY, list: query.list }, true)
                }
              >
                {l('Clear search and filters', 'Rensa sökning och filter')}
              </button>
            )}
          </div>
        </details>
      )}
    </div>
  )
}
