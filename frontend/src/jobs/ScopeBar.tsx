/**
 * The board's entry: Role and Place side by side, with the choice said in words. Place is Stockholms
 * län when none is chosen; the whole country, another county or a municipality of the chosen county
 * is one pick away. Both live in the address (`role`, `place`), so they are kept when the view
 * changes, can be shared, and an explicit "Hela Sverige" (`place=sverige`) survives a reload.
 */
import { l } from '../i18n'
import type { Query } from './query'
import {
  ALL_SWEDEN,
  DEFAULT_PLACE,
  PROFILES,
  PROFILE_KEYS,
  countyOf,
  isCounty,
  placeOf,
  type Profile,
} from './scope'

type Props = {
  query: Query
  onQuery: (q: Query, push?: boolean) => void
  /** Ads each place and role would leave, with the other choices kept (facetCounts). */
  places: Map<string, number>
  roles: Map<string, number>
  /** municipality -> county, from the ads. */
  counties: Map<string, string>
  /** Ads in the scope now. */
  total: number
}

/** A role profile's name in the reader's language. */
export const profileName = (k: Profile) =>
  l(PROFILES[k].names[0], PROFILES[k].names[1])

export function placeName(place: string) {
  const p = placeOf(place)
  return p === ALL_SWEDEN ? l('All of Sweden', 'Hela Sverige') : p
}

export default function ScopeBar({
  query,
  onQuery,
  places,
  roles,
  counties,
  total,
}: Props) {
  const county = countyOf(query.place, counties) ?? 'Stockholms län'
  const countyList = [...places]
    .filter(([p]) => isCounty(p))
    .sort((a, b) => a[0].localeCompare(b[0], 'sv'))
  const towns = [...counties]
    .filter(([, c]) => c === county)
    .map(([m]) => m)
    .sort((a, b) => a.localeCompare(b, 'sv'))
  const n = (m: Map<string, number>, k: string) => ` (${m.get(k) ?? 0})`
  const role = query.role as Profile | ''
  return (
    <div className="ja-scope">
      <label>
        <span className="ja-label">{l('Role', 'Roll')}</span>
        <select
          value={role}
          onChange={(e) => onQuery({ ...query, role: e.target.value }, true)}
        >
          <option value="">{l('Every role', 'Alla roller')}</option>
          {PROFILE_KEYS.map((k) => (
            <option key={k} value={k}>
              {profileName(k)}
              {n(roles, k)}
            </option>
          ))}
        </select>
      </label>
      <label>
        <span className="ja-label">{l('Place', 'Ort')}</span>
        <select
          value={placeOf(query.place)}
          onChange={(e) =>
            onQuery(
              {
                ...query,
                place: e.target.value === DEFAULT_PLACE ? '' : e.target.value,
              },
              true,
            )
          }
        >
          <option value={ALL_SWEDEN}>
            {l('All of Sweden', 'Hela Sverige')}
            {n(places, ALL_SWEDEN)}
          </option>
          <optgroup label={l('County', 'Län')}>
            {countyList.map(([c]) => (
              <option key={c} value={c}>
                {c}
                {n(places, c)}
              </option>
            ))}
          </optgroup>
          <optgroup
            label={l(`Municipalities in ${county}`, `Kommuner i ${county}`)}
          >
            {towns.map((m) => (
              <option key={m} value={m}>
                {m}
                {n(places, m)}
              </option>
            ))}
          </optgroup>
        </select>
      </label>
      <p className="ja-scope-now" role="status">
        {role ? profileName(role) : l('Every role', 'Alla roller')} ·{' '}
        {placeName(query.place)}
        {!query.place && l(' (default)', ' (förval)')} ·{' '}
        {l(
          `${total.toLocaleString()} current ads`,
          `${total.toLocaleString()} aktuella annonser`,
        )}
      </p>
    </div>
  )
}
