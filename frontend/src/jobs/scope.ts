/**
 * The board's entry: a role profile and a place, the scope every list, the technology shares and
 * the watch views read. Pure, for the unit tests.
 *
 * Role profiles and the role categories each covers are platform/helpers/job_roles.py PROFILES
 * (features.json facts.role is a category; contracts carry profile keys).
 * A place is `sverige` (the whole country), a county as JobTech writes it ("Stockholms län") or a
 * municipality ("Solna"); with none chosen it is ALL_SWEDEN. `remote` in an old link is the work
 * form filter now.
 */
import type { Row } from './model.ts'

export const PROFILES = {
  data_engineer: {
    names: ['Data Engineer', 'Data Engineer'],
    roles: ['data_engineering'],
  },
  analytics_engineer: {
    names: ['Analytics Engineer', 'Analytics Engineer'],
    roles: ['analytics_engineering'],
  },
  data_analyst: {
    names: ['Data Analyst', 'Dataanalytiker'],
    roles: ['data_analysis'],
  },
  bi_developer: { names: ['BI developer', 'BI-utvecklare'], roles: ['bi'] },
  data_scientist: {
    names: ['Data Scientist', 'Data Scientist'],
    roles: ['data_science'],
  },
  ml_engineer: {
    names: ['ML Engineer', 'ML Engineer'],
    roles: ['ml_engineering', 'applied_ai'],
  },
  frontend_developer: {
    names: ['Frontend developer', 'Frontendutvecklare'],
    roles: ['frontend'],
  },
  systems_developer: {
    names: ['Systems developer', 'Systemutvecklare'],
    roles: ['python_backend', 'fullstack', 'software'],
  },
} as const satisfies Record<
  string,
  { names: [string, string]; roles: readonly string[] }
>
export type Profile = keyof typeof PROFILES
export const PROFILE_KEYS = Object.keys(PROFILES) as Profile[]

/** The profile of an old link's role category (`role=data_engineering`), or the key itself. */
export function profileOf(value: string): Profile | '' {
  if (value in PROFILES) return value as Profile
  return (
    PROFILE_KEYS.find((k) =>
      (PROFILES[k].roles as readonly string[]).includes(value),
    ) ?? ''
  )
}

/** Whether a role category falls under one of the chosen roles; every category with none chosen. */
export const inProfile = (role: string | undefined, chosen: string) =>
  !chosen ||
  chosen
    .split(',')
    .some((key) =>
      (
        (PROFILES[key as Profile]?.roles as readonly string[] | undefined) ?? [
          key,
        ]
      ).includes(role ?? ''),
    )

export const ALL_SWEDEN = 'sverige'
export const isCounty = (place: string) => place.endsWith(' län')

/** The place a query names, with ALL_SWEDEN for none. */
export const placeOf = (place: string) => place || ALL_SWEDEN

/** Whether an ad's workplace is in the place. An ad with no workplace is only in the whole country. */
export function inPlace(
  municipality: string | null,
  county: string | null,
  place: string,
) {
  const p = placeOf(place)
  if (p === ALL_SWEDEN) return true
  return isCounty(p) ? county === p : municipality === p
}

export const rowInPlace = (r: Row, place: string) =>
  inPlace(r.ad.municipality, r.ad.region, place)

/** The county of a place: itself, a municipality's (from the ads), or none for the whole country. */
export function countyOf(place: string, counties: Map<string, string>) {
  const p = placeOf(place)
  if (p === ALL_SWEDEN) return null
  return isCounty(p) ? p : (counties.get(p) ?? null)
}

/** municipality -> county, as the ads write them. */
export function countiesOf(rows: Row[]) {
  const out = new Map<string, string>()
  for (const r of rows)
    if (r.ad.municipality && r.ad.region)
      out.set(r.ad.municipality, r.ad.region)
  return out
}
