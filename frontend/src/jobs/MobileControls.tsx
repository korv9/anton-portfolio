/**
 * The phone's filter bar: role, experience and location one tap away, grouping and Map/List below,
 * everything else in one panel. Every choice replaces the address, so Back leaves the view and does
 * not step through filters.
 */
import { useRef, useState, type ReactNode } from 'react'
import { l } from '../i18n'
import Dropdown from '../ui/Dropdown'
import { LEVEL_SHORT, WORK_SHORT } from './GroupBar'
import { GROUP_DIM_LABELS, type GroupDim, type GroupOption } from './grouping'
import { num } from './labels'
import {
  DEFAULT_QUERY,
  LEVELS,
  levelsOf,
  WORKS,
  type Facet,
  type Query,
} from './query'
import { CITIES } from './QuickSetup'
import { ROLE_KEYS, roleName, rolesOf } from './roles'
import { ALL_SWEDEN } from './scope'
import { stackOf } from './stack'
import { useSearchText } from './useSearchText'

const DIMS: GroupDim[] = [
  'role',
  'employer',
  'place',
  'industry',
  'seniority',
  'match',
  'employer_type',
  'contract',
]
const LEVEL_ORDER = [
  'early_career',
  'mid',
  'senior',
  'unspecified',
  'graduate',
  'junior_0_1',
  'up_to_3',
  'junior',
  'not_senior',
] satisfies (typeof LEVELS)[number][]
const PUBLISHED: [string, [string, string]][] = [
  ['', ['Any time', 'När som helst']],
  ['1', ['Today', 'I dag']],
  ['7', ['Last 7 days', 'Senaste 7 dagarna']],
  ['30', ['Last 30 days', 'Senaste 30 dagarna']],
]
const SORTS: [string, [string, string]][] = [
  ['', ['Best fit', 'Bäst passning']],
  ['published', ['Newest', 'Nyast']],
  ['deadline', ['Closing soon', 'Stänger snart']],
]

/** Filters the panel sets; role, experience and location have their own buttons. */
const PANEL: (keyof Query)[] = [
  'q',
  'skill',
  'industry',
  'work',
  'pub',
  'match',
  'hire',
  'has_contract',
  'no_clearance',
  'org',
]
const FILTERS: (keyof Query)[] = ['role', 'level', 'place', ...PANEL]

/** Any filter chosen, so an empty choice can be told from "nothing chosen yet". */
export const anyFilter = (q: Query) =>
  FILTERS.some((k) => q[k] !== DEFAULT_QUERY[k])

const withoutFilters = (q: Query): Query => ({
  ...q,
  ...Object.fromEntries(FILTERS.map((k) => [k, DEFAULT_QUERY[k]])),
  skill_mode: '',
  skill_strength: '',
  groups: '',
})

type Props = {
  query: Query
  onQuery: (q: Query) => void
  dim: GroupDim
  /** None while the ads load. */
  counts: Record<Facet, Map<string, number>> | null
  industries: GroupOption[]
  orgName?: string
  stack: string[]
  total: number | null
  hasSaved: boolean
  onUseSaved: () => void
  onSave: () => void
  onEditSetup: () => void
}

export default function MobileControls({
  query,
  onQuery,
  dim,
  counts,
  industries,
  orgName,
  stack,
  total,
  hasSaved,
  onUseSaved,
  onSave,
  onEditSetup,
}: Props) {
  const panel = useRef<HTMLDialogElement>(null)
  const [text, setText] = useSearchText(query.q, (q) =>
    onQuery({ ...query, q }),
  )
  const [find, setFind] = useState('')
  const [allTech, setAllTech] = useState(false)
  const set = (patch: Partial<Query>) => onQuery({ ...query, ...patch })
  const flip = (list: string[], v: string) =>
    (list.includes(v) ? list.filter((x) => x !== v) : [...list, v]).join(',')
  const contracts = query.map === 'contracts'
  const roles = rolesOf(query.role)
  const levels = levelsOf(query.level)
  const skills = stackOf(query.skill)
  const place = query.place === ALL_SWEDEN ? '' : query.place
  const n = (f: Facet, k: string) =>
    counts && (
      <span className="dropdown-count">{num(counts[f].get(k) ?? 0)}</span>
    )
  /** The visible text starts the accessible name, for voice control. */
  const filterButton = (label: string, chosen: string[]) => {
    const visible = chosen.length ? `${label} · ${chosen.length}` : label
    return {
      label: <span>{visible}</span>,
      name: `${visible}: ${chosen.join(', ') || l('all', 'alla')}`,
    }
  }

  const roleOrder = counts
    ? [...ROLE_KEYS].sort(
        (a, b) => (counts.role.get(b) ?? 0) - (counts.role.get(a) ?? 0),
      )
    : ROLE_KEYS
  const wanted = find.trim().toLocaleLowerCase('sv')
  const places = [
    ...CITIES,
    ...[...(counts?.place ?? [])]
      .sort((a, b) => b[1] - a[1])
      .map(([p]) => p)
      .filter((p) => p !== ALL_SWEDEN && !CITIES.includes(p)),
  ]
    .filter((p) => p.toLocaleLowerCase('sv').includes(wanted))
    .slice(0, 30)
  if (place && !places.includes(place) && !wanted) places.unshift(place)
  const techs = [...(counts?.skill ?? [])]
    .sort((a, b) => b[1] - a[1] || a[0].localeCompare(b[0]))
    .map(([s]) => s)
  const shownTechs = [
    ...new Set([...skills, ...(allTech ? techs : techs.slice(0, 16))]),
  ]
  const panelCount = PANEL.reduce(
    (sum, k) =>
      sum +
      (k === 'skill' ? skills.length : Number(query[k] !== DEFAULT_QUERY[k])),
    0,
  )

  const active: [string, string, Partial<Query>][] = [
    ...roles.map((r): [string, string, Partial<Query>] => [
      `role-${r}`,
      roleName(r),
      { role: flip(roles, r) },
    ]),
    ...levels.map((v): [string, string, Partial<Query>] => [
      `level-${v}`,
      v === 'unspecified'
        ? l('Level not specified', 'Nivå ej angiven')
        : l(...LEVEL_SHORT[v]),
      { level: flip(levels, v) },
    ]),
    ...skills.map((s): [string, string, Partial<Query>] => [
      `skill-${s}`,
      s,
      { skill: flip(skills, s) },
    ]),
  ]
  const one = (key: keyof Query, label: string) => {
    if (query[key] !== DEFAULT_QUERY[key])
      active.push([key, label, { [key]: DEFAULT_QUERY[key] }])
  }
  if (place) one('place', place)
  one('q', `“${query.q}”`)
  one('work', l(...(WORK_SHORT[query.work] ?? ['', ''])))
  one(
    'industry',
    industries.find((o) => o.key === query.industry)?.label ??
      l('Industry', 'Bransch'),
  )
  one('pub', l(...(PUBLISHED.find(([k]) => k === query.pub)?.[1] ?? ['', ''])))
  one('match', l('Matches my stack', 'Matchar min stack'))
  one(
    'hire',
    query.hire === 'direct'
      ? l('Direct employer', 'Direkt arbetsgivare')
      : l('Consultancy or staffing', 'Konsult eller bemanning'),
  )
  one('has_contract', l('Won public contract', 'Vunnit offentligt kontrakt'))
  one('no_clearance', l('No security clearance', 'Utan säkerhetsprövning'))
  one('org', orgName ?? query.org)

  const check = (
    key: string,
    label: string,
    on: boolean,
    onChange: () => void,
    count?: ReactNode,
  ) => (
    <label key={key}>
      <input type="checkbox" checked={on} onChange={onChange} />
      {label}
      {count}
    </label>
  )
  const chips = (
    label: string,
    options: [string, string][],
    value: string,
    pick: (v: string) => void,
  ) => (
    <fieldset>
      <legend>{label}</legend>
      <div className="mm-chips">
        {options.map(([k, name]) => (
          <button
            key={k}
            type="button"
            className="mm-chip"
            aria-pressed={value === k}
            onClick={() => pick(k)}
          >
            {name}
          </button>
        ))}
      </div>
    </fieldset>
  )

  return (
    <div className="mm-controls">
      <div className="mm-row mm-row-filters">
        <Dropdown
          className="mm-select"
          {...filterButton(l('Role', 'Roll'), roles.map(roleName))}
        >
          {roleOrder.map((k) =>
            check(
              k,
              roleName(k),
              roles.includes(k),
              () => set({ role: flip(roles, k) }),
              n('role', k),
            ),
          )}
        </Dropdown>
        {!contracts && (
          <Dropdown
            className="mm-select"
            {...filterButton(
              l('Level', 'Nivå'),
              levels.map((v) => l(...LEVEL_SHORT[v])),
            )}
          >
            {LEVEL_ORDER.map((k) =>
              check(
                k,
                l(...LEVEL_SHORT[k]),
                levels.includes(k),
                () => set({ level: flip(levels, k) }),
                n('level', k),
              ),
            )}
          </Dropdown>
        )}
        <Dropdown
          className="mm-select"
          align="end"
          {...filterButton(l('Location', 'Ort'), place ? [place] : [])}
        >
          {(close) => (
            <>
              <input
                type="search"
                className="mm-find"
                aria-label={l('Find a place', 'Hitta en ort')}
                placeholder={l('Find a place…', 'Hitta en ort…')}
                value={find}
                onChange={(e) => setFind(e.target.value)}
              />
              {!contracts &&
                check(
                  'remote',
                  l('Remote only', 'Bara distans'),
                  query.work === 'remote',
                  () => set({ work: query.work === 'remote' ? '' : 'remote' }),
                  n('work', 'remote'),
                )}
              {['', ...places].map((p) => (
                <button
                  key={p}
                  type="button"
                  aria-pressed={place === p}
                  onClick={() => {
                    setFind('')
                    set({ place: p })
                    close()
                  }}
                >
                  {p || l('All of Sweden', 'Hela Sverige')}
                  {n('place', p || ALL_SWEDEN)}
                </button>
              ))}
            </>
          )}
        </Dropdown>
      </div>

      <div className="mm-row">
        {!contracts && query.view !== 'list' && (
          <select
            className="mm-select"
            aria-label={l('Group by', 'Gruppera efter')}
            value={dim}
            onChange={(e) =>
              set({ group: e.target.value, sub: '', groups: '', focus: '' })
            }
          >
            {DIMS.filter((d) => d !== 'match' || stack.length > 0).map((d) => (
              <option key={d} value={d}>
                {l(...GROUP_DIM_LABELS[d])}
              </option>
            ))}
          </select>
        )}
        {!contracts && (
          <div className="mm-switch" role="group" aria-label={l('View', 'Vy')}>
            {(
              [
                ['', ['Map', 'Karta']],
                ['list', ['List', 'Lista']],
              ] as [string, [string, string]][]
            ).map(([v, name]) => (
              <button
                key={v}
                type="button"
                aria-pressed={(query.view === 'list') === (v === 'list')}
                onClick={() => set({ view: v })}
              >
                {l(...name)}
              </button>
            ))}
          </div>
        )}
        <button
          type="button"
          className="mm-select mm-filters"
          aria-haspopup="dialog"
          onClick={() => panel.current?.showModal()}
        >
          {l('Filters', 'Filter')}
          {panelCount > 0 && ` (${panelCount})`}
        </button>
      </div>

      {active.length > 0 && (
        <div
          className="mm-chips"
          role="group"
          aria-label={l('Active filters', 'Aktiva filter')}
        >
          {active.map(([key, label, patch]) => (
            <button
              key={key}
              type="button"
              className="mm-active"
              aria-label={l(`Remove ${label}`, `Ta bort ${label}`)}
              onClick={() => set(patch)}
            >
              {label} <span aria-hidden="true">×</span>
            </button>
          ))}
          <button
            type="button"
            className="mm-text"
            onClick={() => onQuery(withoutFilters(query))}
          >
            {l('Clear all', 'Rensa alla')}
          </button>
        </div>
      )}

      <p className="mm-total">
        <span role="status">
          {total != null &&
            `${num(total)} ${contracts ? l('contracts', 'kontrakt') : l('jobs', 'jobb')}`}
        </span>
        <button type="button" className="mm-text" onClick={onEditSetup}>
          {hasSaved
            ? l('Edit my choices', 'Ändra mina val')
            : l('Quick Setup', 'Snabbval')}
        </button>
      </p>

      <dialog
        ref={panel}
        className="mm-panel"
        aria-label={l('Filters', 'Filter')}
        // The form fills the dialog box, so a click on the dialog itself is on its backdrop.
        onClick={(e) => e.target === e.currentTarget && panel.current?.close()}
      >
        <header className="mm-panel-head">
          <h2>{l('Filters', 'Filter')}</h2>
          <button
            type="button"
            className="mm-text"
            onClick={() => panel.current?.close()}
          >
            {l('Close', 'Stäng')}
          </button>
        </header>
        <div className="mm-panel-body">
          <input
            type="search"
            className="mm-find"
            aria-label={l('Search jobs', 'Sök jobb')}
            placeholder={l(
              'Title, employer or technology…',
              'Titel, arbetsgivare eller teknik…',
            )}
            value={text}
            onChange={(e) => setText(e.target.value)}
          />
          {!contracts && (
            <>
              {chips(
                l('Sort', 'Sortera'),
                SORTS.map(([k, v]) => [k, l(...v)]),
                query.sort,
                (sort) => set({ sort }),
              )}
              {chips(
                l('Published', 'Publicerad'),
                PUBLISHED.map(([k, v]) => [k, l(...v)]),
                query.pub,
                (pub) => set({ pub }),
              )}
              {chips(
                l('Work form', 'Arbetsform'),
                [
                  ['', l('Any', 'Alla')],
                  ...WORKS.map((w): [string, string] => [
                    w,
                    l(...WORK_SHORT[w]),
                  ]),
                ],
                query.work,
                (work) => set({ work }),
              )}
              <details open={skills.length > 0}>
                <summary>
                  {l('Technology', 'Teknik')}
                  {skills.length > 0 && ` (${skills.length})`}
                </summary>
                <div className="mm-chips">
                  {shownTechs.map((s) => (
                    <button
                      key={s}
                      type="button"
                      className="mm-chip"
                      aria-pressed={skills.includes(s)}
                      onClick={() => set({ skill: flip(skills, s) })}
                    >
                      {s}
                    </button>
                  ))}
                  {techs.length > 16 && (
                    <button
                      type="button"
                      className="mm-text"
                      onClick={() => setAllTech(!allTech)}
                    >
                      {allTech
                        ? l('Show fewer', 'Visa färre')
                        : l(
                            `Show all (${techs.length})`,
                            `Visa alla (${techs.length})`,
                          )}
                    </button>
                  )}
                </div>
                {skills.length > 1 && (
                  <label className="mm-check">
                    <input
                      type="checkbox"
                      checked={query.skill_mode === 'any'}
                      onChange={(e) =>
                        set({ skill_mode: e.target.checked ? 'any' : '' })
                      }
                    />
                    {l(
                      'Any of these is enough',
                      'Det räcker med någon av dessa',
                    )}
                  </label>
                )}
              </details>
              <details
                open={Boolean(
                  query.industry ||
                  query.hire ||
                  query.has_contract ||
                  query.no_clearance,
                )}
              >
                <summary>{l('Employer', 'Arbetsgivare')}</summary>
                {industries.length > 0 && (
                  <select
                    className="mm-select"
                    aria-label={l('Industry', 'Bransch')}
                    value={query.industry}
                    onChange={(e) => set({ industry: e.target.value })}
                  >
                    <option value="">
                      {l('Every industry', 'Alla branscher')}
                    </option>
                    {industries.map((o) => (
                      <option key={o.key} value={o.key}>
                        {o.label} ({num(o.count)})
                      </option>
                    ))}
                  </select>
                )}
                {chips(
                  l('Type', 'Typ'),
                  [
                    ['', l('Any', 'Alla')],
                    ['direct', l('Direct employer', 'Direkt arbetsgivare')],
                    [
                      'intermediary',
                      l('Consultancy or staffing', 'Konsult eller bemanning'),
                    ],
                  ],
                  query.hire,
                  (hire) => set({ hire }),
                )}
                <label className="mm-check">
                  <input
                    type="checkbox"
                    checked={query.has_contract === '1'}
                    onChange={(e) =>
                      set({ has_contract: e.target.checked ? '1' : '' })
                    }
                  />
                  {l('Won public contract', 'Vunnit offentligt kontrakt')}
                </label>
                <label className="mm-check">
                  <input
                    type="checkbox"
                    checked={query.no_clearance === '1'}
                    onChange={(e) =>
                      set({ no_clearance: e.target.checked ? '1' : '' })
                    }
                  />
                  {l('No security clearance', 'Utan säkerhetsprövning')}
                </label>
              </details>
              {stack.length > 0 && (
                <label className="mm-check">
                  <input
                    type="checkbox"
                    checked={query.match === '1'}
                    onChange={(e) =>
                      set({
                        match: e.target.checked ? '1' : '',
                        stack: stack.join(','),
                      })
                    }
                  />
                  {l(
                    'Only jobs that match my stack',
                    'Bara jobb som matchar min stack',
                  )}
                </label>
              )}
            </>
          )}
          {chips(
            l('Show', 'Visa'),
            [
              ['', l('Jobs', 'Jobb')],
              ['contracts', l('Public contracts', 'Offentliga kontrakt')],
            ],
            contracts ? 'contracts' : '',
            (map) => set({ map, group: '', sub: '', groups: '', sort: '' }),
          )}
          <div className="mm-chips">
            {anyFilter(query) && (
              <button type="button" className="mm-text" onClick={onSave}>
                {l('Save as my choices', 'Spara som mina val')}
              </button>
            )}
            {hasSaved && (
              <button type="button" className="mm-text" onClick={onUseSaved}>
                {l('Use my saved choices', 'Använd mina sparade val')}
              </button>
            )}
          </div>
        </div>
        <div className="mm-panel-foot">
          <button
            type="button"
            className="mm-text"
            onClick={() => onQuery(withoutFilters(query))}
          >
            {l('Clear all', 'Rensa alla')}
          </button>
          <button
            type="button"
            className="mm-primary"
            onClick={() => panel.current?.close()}
          >
            {total == null
              ? l('Show results', 'Visa resultat')
              : l(`Show ${num(total)}`, `Visa ${num(total)}`)}
          </button>
        </div>
      </dialog>
    </div>
  )
}
