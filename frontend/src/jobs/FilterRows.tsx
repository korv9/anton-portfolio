/**
 * The phone's filter rows, shared by My choices and the panel with every filter: a label, what is
 * chosen and a list that unfolds. Every row reads and writes the one query in the address.
 */
import { useState, type MouseEvent, type ReactNode } from 'react'
import { l } from '../i18n'
import { Chevron, TONES } from './BrickMarks'
import { LEVEL_SHORT, WORK_SHORT } from './GroupBar'
import { num } from './labels'
import type { ExpTone } from './model'
import {
  DEFAULT_QUERY,
  EARLY_CAREER_ENABLED,
  hasJuniorLevelSelected,
  LEVELS,
  levelsOf,
  type Facet,
  type Query,
} from './query'
import { NO_ROLE, ROLE_KEYS, roleName, rolesOf } from './roles'
import { ALL_SWEDEN } from './scope'

export type Counts = Record<Facet, Map<string, number>> | null

const FILTERS: (keyof Query)[] = [
  'role',
  'level',
  'graduate',
  'place',
  'work',
  'q',
  'skill',
  'industry',
  'pub',
  'match',
  'hire',
  'source',
  'has_contract',
  'no_clearance',
  'org',
]
/** Filters My choices does not show, counted beside Filters. */
export const hiddenFilters = (q: Query) =>
  FILTERS.slice(4).filter(
    (k) => q[k] !== DEFAULT_QUERY[k] && !(k === 'work' && q.work === 'remote'),
  ).length
export const filterKey = (q: Query) =>
  JSON.stringify([...FILTERS.map((k) => q[k]), q.skill_mode, q.skill_strength])
/** Any filter chosen, so an empty choice can be told from "nothing chosen yet". */
export const anyFilter = (q: Query) =>
  FILTERS.some((k) => q[k] !== DEFAULT_QUERY[k])
export const withoutFilters = (q: Query): Query => ({
  ...q,
  ...Object.fromEntries(FILTERS.map((k) => [k, DEFAULT_QUERY[k]])),
  junior_friendly: '',
  skill_mode: '',
  skill_strength: '',
  groups: '',
})

/** The level filter that holds exactly the ads of one brick colour. */
export const TONE_LEVEL: Record<ExpTone, string> = {
  junior: 'early_career',
  mid: 'mid',
  senior: 'senior',
  student: 'student',
  none: 'unspecified',
}
const levelName = (level: string) => {
  const tone = TONES.find(([t]) => TONE_LEVEL[t] === level)
  return l(...(tone?.[1] ?? LEVEL_SHORT[level]))
}
const CITIES = ['Stockholm', 'Göteborg', 'Malmö']
const placeName = (p: string) => (p === 'Göteborg' ? l('Gothenburg', p) : p)
const FIRST_ROLES = [
  'data_engineer',
  'data_analyst',
  'analytics_engineer',
  'ml_engineer',
  'systems_developer',
  'frontend_developer',
  'devops_cloud',
  'security',
  'qa_test',
]

export const flip = (list: string[], v: string) =>
  (list.includes(v) ? list.filter((x) => x !== v) : [...list, v]).join(',')

const some = (names: string[], none: string) =>
  names.length > 2
    ? `${names[0]} +${names.length - 1}`
    : names.join(', ') || none
const placeOf = (q: Query) => (q.place === ALL_SWEDEN ? '' : q.place)
const roleText = (q: Query, none: string) =>
  some(rolesOf(q.role).map(roleName), none)
const levelText = (q: Query, none: string) =>
  [
    some(levelsOf(q.level).map(levelName), ''),
    q.graduate && l('New graduates', 'Nyexade'),
  ]
    .filter(Boolean)
    .join(', ') || none
const placeText = (q: Query, none: string) =>
  [placeName(placeOf(q)), q.work === 'remote' && l(...WORK_SHORT.remote)]
    .filter(Boolean)
    .join(', ') || none

/** "Data Engineer · Junior · Stockholm", or empty. */
export const summary = (q: Query) =>
  [roleText(q, ''), levelText(q, ''), placeText(q, '')]
    .filter(Boolean)
    .join(' · ')

export function ChoiceRow({
  label,
  value,
  chosen,
  open,
  onToggle,
  children,
}: {
  label: string
  value: string
  chosen: boolean
  open: boolean
  onToggle: () => void
  children: ReactNode
}) {
  return (
    <div className="mm-choice">
      <button type="button" aria-expanded={open} onClick={onToggle}>
        <span>{label}</span>
        <span className="mm-choice-value" data-chosen={chosen || undefined}>
          {value}
        </span>
        <Chevron />
      </button>
      {open && (
        <div className="mm-options" role="group" aria-label={label}>
          {children}
        </div>
      )}
    </div>
  )
}

export function Option({
  on,
  onClick,
  count,
  children,
}: {
  on: boolean
  onClick: () => void
  /** Undefined while the ads load. */
  count?: number
  children: ReactNode
}) {
  return (
    <button
      type="button"
      className="mm-option"
      aria-pressed={on}
      onClick={onClick}
    >
      <svg viewBox="0 0 12 10" aria-hidden="true">
        <path d="M1 5.5 4.5 9 11 1" />
      </svg>
      <span>{children}</span>
      {count != null && <span className="mm-count">{num(count)}</span>}
    </button>
  )
}

/** One unfolded row at a time keeps the list short. */
export function useOneOpen() {
  const [open, setOpen] = useState('')
  return (key: string) => ({
    open: open === key,
    onToggle: () => setOpen(open === key ? '' : key),
  })
}

/**
 * Focus falls out of the page when the control that was used disappears with its answer. It goes to
 * the nearest one that is left: the sixth job of an unfolded day, the row, or the top of the view.
 */
export function keepFocus(e: MouseEvent) {
  const from = e.target as Element
  const day = from.closest('.mm-feed section')
  const row = from.closest('.mm-choice')
  const view = from.closest('.mm-panel') ?? from.closest('.mm')
  setTimeout(() => {
    if (document.activeElement !== document.body) return
    const next =
      day?.querySelector('li:nth-child(6) a') ??
      row?.querySelector('button') ??
      view?.querySelector('.mm-icon, .mm-setup-head')
    if (next?.isConnected) (next as HTMLElement).focus({ preventScroll: true })
  }, 60)
}

type Props = {
  query: Query
  onQuery: (q: Query) => void
  counts: Counts
  row: ReturnType<typeof useOneOpen>
  /** Also the finer levels, for the panel with every filter. */
  every?: boolean
}

/** Role, level and location. */
export function MainRows({ query, onQuery, counts, row, every }: Props) {
  const [allRoles, setAllRoles] = useState(false)
  const [allPlaces, setAllPlaces] = useState(false)
  const [find, setFind] = useState('')
  const set = (patch: Partial<Query>) => onQuery({ ...query, ...patch })
  const n = (f: Facet, k: string) =>
    counts ? (counts[f].get(k) ?? 0) : undefined
  const roles = rolesOf(query.role)
  const levels = levelsOf(query.level)
  const place = placeOf(query)

  const main = Object.values(TONE_LEVEL)
  const shownLevels = [
    ...main,
    ...LEVELS.filter((v) => !main.includes(v) && (every || levels.includes(v))),
  ]
  const wanted = find.trim().toLocaleLowerCase('sv')
  const more = [...(counts?.place ?? [])]
    .sort((a, b) => b[1] - a[1])
    .map(([p]) => p)
    .filter(
      (p) =>
        p !== ALL_SWEDEN &&
        !CITIES.includes(p) &&
        p !== place &&
        p.toLocaleLowerCase('sv').includes(wanted),
    )
    .slice(0, 20)
  const places = [
    '',
    ...CITIES,
    ...(place && !CITIES.includes(place) ? [place] : []),
  ]
  const location = row('place')
  return (
    <>
      <ChoiceRow
        label={l('Role', 'Roll')}
        value={roleText(query, l('All roles', 'Alla roller'))}
        chosen={roles.length > 0}
        {...row('role')}
      >
        <Option on={!roles.length} onClick={() => set({ role: '' })}>
          {l('All roles', 'Alla roller')}
        </Option>
        {[
          ...FIRST_ROLES,
          ...ROLE_KEYS.filter((k) => !FIRST_ROLES.includes(k)),
          ...(roles.includes(NO_ROLE) ? [NO_ROLE] : []),
        ]
          .filter(
            (k) => allRoles || FIRST_ROLES.includes(k) || roles.includes(k),
          )
          .map((k) => (
            <Option
              key={k}
              on={roles.includes(k)}
              count={n('role', k)}
              onClick={() => set({ role: flip(roles, k) })}
            >
              {roleName(k)}
            </Option>
          ))}
        {!allRoles && (
          <button
            type="button"
            className="mm-text"
            onClick={() => setAllRoles(true)}
          >
            {l('More roles', 'Fler roller')}
          </button>
        )}
      </ChoiceRow>
      <ChoiceRow
        label={l('Level', 'Nivå')}
        value={levelText(query, l('All levels', 'Alla nivåer'))}
        chosen={levels.length > 0 || Boolean(query.graduate)}
        {...row('level')}
      >
        <Option on={!levels.length} onClick={() => set({ level: '' })}>
          {l('All levels', 'Alla nivåer')}
        </Option>
        {shownLevels.map((k) => (
          <Option
            key={k}
            on={levels.includes(k)}
            count={n('level', k)}
            onClick={() => set({ level: flip(levels, k) })}
          >
            {main.includes(k) ? levelName(k) : l(...LEVEL_SHORT[k])}
          </Option>
        ))}
        <Option
          on={query.graduate === '1'}
          count={n('graduate', '1')}
          onClick={() => set({ graduate: query.graduate ? '' : '1' })}
        >
          {l('Only open to new graduates', 'Bara öppet för nyexade')}
        </Option>
        {EARLY_CAREER_ENABLED && hasJuniorLevelSelected(query.level) && (
          <Option
            on={query.junior_friendly === '1'}
            onClick={() =>
              set({ junior_friendly: query.junior_friendly ? '' : '1' })
            }
          >
            {l('Include junior-friendly roles', 'Visa även juniorvänliga jobb')}
          </Option>
        )}
      </ChoiceRow>
      <ChoiceRow
        label={l('Location', 'Ort')}
        value={placeText(query, l('All of Sweden', 'Hela Sverige'))}
        chosen={Boolean(place) || query.work === 'remote'}
        {...location}
      >
        {places.map((p) => (
          <Option
            key={p}
            on={place === p}
            count={n('place', p || ALL_SWEDEN)}
            onClick={() => {
              set({ place: p })
              location.onToggle()
            }}
          >
            {placeName(p) || l('All of Sweden', 'Hela Sverige')}
          </Option>
        ))}
        <Option
          on={query.work === 'remote'}
          count={n('work', 'remote')}
          onClick={() => set({ work: query.work === 'remote' ? '' : 'remote' })}
        >
          {l('Remote only', 'Bara distans')}
        </Option>
        {allPlaces ? (
          <>
            <input
              type="search"
              className="mm-find"
              aria-label={l('Find a place', 'Hitta en ort')}
              placeholder={l('Municipality or county…', 'Kommun eller län…')}
              value={find}
              onChange={(e) => setFind(e.target.value)}
            />
            {more.map((p) => (
              <Option
                key={p}
                on={place === p}
                count={n('place', p)}
                onClick={() => {
                  set({ place: p })
                  location.onToggle()
                }}
              >
                {p}
              </Option>
            ))}
          </>
        ) : (
          <button
            type="button"
            className="mm-text"
            onClick={() => setAllPlaces(true)}
          >
            {l('More locations', 'Fler orter')}
          </button>
        )}
      </ChoiceRow>
    </>
  )
}
