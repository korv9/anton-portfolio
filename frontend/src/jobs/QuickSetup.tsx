/**
 * Quick Setup: role, experience and location in one short form above the mobile map. Optional, and
 * usable while the ads still load. The answers are the visitor's saved preferences.
 */
import { useDeferredValue, useMemo, useState } from 'react'
import { l } from '../i18n'
import { LEVEL_SHORT } from './GroupBar'
import { num } from './labels'
import type { Row } from './model'
import type { UserPreferences } from './preferences'
import { DEFAULT_QUERY, facetCounts, levelsOf, search } from './query'
import { roleName, rolesOf, ROLE_KEYS } from './roles'

const FIRST_ROLES = [
  'data_engineer',
  'data_analyst',
  'ml_engineer',
  'systems_developer',
  'devops_cloud',
  'security',
]
const LEVEL_CHIPS: [string, [string, string]][] = [
  ['early_career', ['Junior', 'Junior']],
  ['mid', ['Mid-level', 'Medel']],
  ['senior', ['Senior', 'Senior']],
]
export const CITIES = ['Stockholm', 'Göteborg', 'Malmö']

const toggle = (list: string[], value: string) =>
  list.includes(value) ? list.filter((v) => v !== value) : [...list, value]

type Choice = Pick<UserPreferences, 'role' | 'level' | 'place' | 'work'>
type Props = {
  saved: UserPreferences
  /** Every ad, or none while they load; the button then shows no number. */
  rows: Row[] | null
  day: string
  editing: boolean
  onDone: (choice: Choice) => void
  onSkip: () => void
  onClear: () => void
  /** The visitor has started answering. */
  onStart: () => void
}

export default function QuickSetup({
  saved,
  rows,
  day,
  editing,
  onDone,
  onSkip,
  onClear,
  onStart,
}: Props) {
  const [roles, setRoles] = useState(() => rolesOf(saved.role))
  const [levels, setLevels] = useState(() => {
    const all = levelsOf(saved.level)
    return all.length > 1 ? all.filter((v) => v !== 'unspecified') : all
  })
  const [open, setOpen] = useState(
    () => !saved.level || saved.level.includes('unspecified'),
  )
  const [place, setPlace] = useState(saved.place)
  const [remote, setRemote] = useState(saved.work === 'remote')
  const [allRoles, setAllRoles] = useState(() =>
    rolesOf(saved.role).some((r) => !FIRST_ROLES.includes(r)),
  )

  const choice = useMemo<Choice>(
    () => ({
      role: roles.join(','),
      level: levels.length
        ? [...new Set([...levels, ...(open ? ['unspecified'] : [])])].join(',')
        : '',
      place,
      // Hybrid or on-site, chosen in the filter panel, has no button here and is kept.
      work: remote ? 'remote' : saved.work === 'remote' ? '' : saved.work,
    }),
    [roles, levels, open, place, remote, saved.work],
  )
  const settled = useDeferredValue(choice)
  const query = {
    ...DEFAULT_QUERY,
    no_clearance: saved.no_clearance,
    ...settled,
  }
  const count = useMemo(
    () => rows && search(rows, query, day).length,
    [rows, settled, day],
  )
  const facets = useMemo(
    () => rows && facetCounts(rows, query),
    [rows, settled],
  )
  const places = useMemo(
    () =>
      [...(facets?.place ?? [])]
        .map(([name]) => name)
        .filter((p) => p !== 'sverige' && !CITIES.includes(p))
        .sort((a, b) => a.localeCompare(b, 'sv')),
    [facets],
  )
  const chip = (
    key: string,
    label: string,
    on: boolean,
    onClick: () => void,
  ) => (
    <button
      key={key}
      type="button"
      className="mm-chip"
      aria-pressed={on}
      onClick={() => {
        onStart()
        onClick()
      }}
    >
      {label}
    </button>
  )
  const unspecified = facets?.level.get('unspecified')

  return (
    <section
      className="mm-setup"
      aria-labelledby="mm-setup-title"
      onChangeCapture={onStart}
    >
      <h2 id="mm-setup-title">
        {l('What are you looking for?', 'Vad letar du efter?')}
      </h2>
      <div role="group" aria-label={l('Role', 'Roll')} className="mm-chips">
        {(allRoles
          ? [
              ...FIRST_ROLES,
              ...ROLE_KEYS.filter((k) => !FIRST_ROLES.includes(k)),
            ]
          : FIRST_ROLES
        ).map((k) =>
          chip(k, roleName(k), roles.includes(k), () =>
            setRoles(toggle(roles, k)),
          ),
        )}
        {!allRoles && (
          <button
            type="button"
            className="mm-text"
            onClick={() => setAllRoles(true)}
          >
            {l('More roles', 'Fler roller')}
          </button>
        )}
      </div>
      <div
        role="group"
        aria-label={l('Experience', 'Erfarenhet')}
        className="mm-chips"
      >
        {[
          ...LEVEL_CHIPS,
          // Finer levels saved from the filter bar stay visible and removable.
          ...levelsOf(saved.level)
            .filter((v) => !LEVEL_CHIPS.some(([k]) => k === v))
            .filter((v) => v !== 'unspecified' || saved.level === v)
            .map((v) => [v, LEVEL_SHORT[v]] as (typeof LEVEL_CHIPS)[number]),
        ].map(([k, name]) =>
          chip(k, l(...name), levels.includes(k), () =>
            setLevels(toggle(levels, k)),
          ),
        )}
        {chip('all', l('All levels', 'Alla nivåer'), !levels.length, () =>
          setLevels([]),
        )}
        {levels.length > 0 && (
          <label className="mm-check">
            <input
              type="checkbox"
              checked={open}
              onChange={(e) => setOpen(e.target.checked)}
            />
            {l(
              'Include jobs that state no level',
              'Ta med jobb som inte anger nivå',
            )}
            {unspecified != null && ` (${num(unspecified)})`}
          </label>
        )}
      </div>
      <div role="group" aria-label={l('Location', 'Ort')} className="mm-chips">
        {CITIES.map((c) =>
          chip(c, c === 'Göteborg' ? l('Gothenburg', c) : c, place === c, () =>
            setPlace(place === c ? '' : c),
          ),
        )}
        {chip('all', l('All Sweden', 'Hela Sverige'), !place, () =>
          setPlace(''),
        )}
        {chip('remote', l('Remote only', 'Bara distans'), remote, () =>
          setRemote(!remote),
        )}
        {(places.length > 0 || (place && !CITIES.includes(place))) && (
          <select
            className="mm-chip"
            aria-label={l('More locations', 'Fler orter')}
            data-on={(place && !CITIES.includes(place)) || undefined}
            value={CITIES.includes(place) ? '' : place}
            onChange={(e) => setPlace(e.target.value)}
          >
            <option value="">{l('More locations', 'Fler orter')}</option>
            {[
              ...new Set([
                ...(place && !CITIES.includes(place) ? [place] : []),
                ...places,
              ]),
            ].map((p) => (
              <option key={p}>{p}</option>
            ))}
          </select>
        )}
      </div>
      <div className="mm-setup-actions">
        <button
          type="button"
          className="mm-primary"
          onClick={() => onDone(choice)}
        >
          {count == null
            ? l('Show matching jobs', 'Visa matchande jobb')
            : l(
                `Show ${num(count)} matching ${count === 1 ? 'job' : 'jobs'}`,
                `Visa ${num(count)} matchande jobb`,
              )}
        </button>
        <button type="button" className="mm-text" onClick={onSkip}>
          {editing
            ? l('Cancel', 'Avbryt')
            : l('Skip · Show everything', 'Hoppa över · Visa allt')}
        </button>
        {editing && (
          <button type="button" className="mm-text" onClick={onClear}>
            {l('Clear saved choices', 'Rensa sparade val')}
          </button>
        )}
      </div>
    </section>
  )
}
