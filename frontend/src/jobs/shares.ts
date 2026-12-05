/**
 * The core technologies of a role and place, with real shares: of the current, unique Platsbanken
 * ads with their whole text in the scope (not removed, not past the deadline, not a copy, not an
 * ad only other boards carry), the share that names each technology. Languages, databases, cloud,
 * platforms and frameworks only: ways of working (agile, Scrum) are left out. At most CORE, with
 * the pinned technologies of a profile always among them so they can be compared. The stack may
 * weigh the sort of the list; it never changes a share. Pure, for the unit tests.
 */
import type { Feature, Row } from './model.ts'
import type { Profile } from './scope.ts'

export const CORE = 8
/** Below this many ads a share is shown with a warning that the base is small. */
export const SMALL = 20
const KINDS = new Set([
  'language',
  'database',
  'cloud',
  'platform',
  'framework',
])
/** Always shown for a profile, so the choice between them can be compared. */
const PINNED: Partial<Record<Profile, string[]>> = {
  data_engineer: ['Databricks', 'Microsoft Fabric'],
}

export type Share = { name: string; kind: string; ads: number; share: number }

/** The base: the current, unique Platsbanken ads with whole text among the scoped rows. */
export const base = (rows: Row[]) =>
  rows.filter(
    (r) =>
      !r.external && !r.ad.removed_at && !r.ad.expired && !r.ad.duplicate_of,
  )

export function coreShares(
  scoped: Row[],
  catalogue: Feature[],
  profile: Profile | '',
): { total: number; shares: Share[] } {
  if (!catalogue.length) return { total: 0, shares: [] }
  const ads = base(scoped)
  const kind = new Map(catalogue.map((f) => [f.name, f.kind]))
  const count = new Map<string, number>()
  for (const r of ads)
    for (const f of new Set(r.features ?? []))
      if (KINDS.has(kind.get(f) ?? '')) count.set(f, (count.get(f) ?? 0) + 1)
  const share = (name: string): Share => ({
    name,
    kind: kind.get(name) ?? '',
    ads: count.get(name) ?? 0,
    share: ads.length ? (count.get(name) ?? 0) / ads.length : 0,
  })
  const pinned = (profile && PINNED[profile]) || []
  const ranked = [...count.keys()]
    .filter((n) => !pinned.includes(n))
    .map(share)
    .sort((a, b) => b.ads - a.ads || a.name.localeCompare(b.name, 'sv'))
  const shares = [
    ...ranked.slice(0, CORE - pinned.length),
    ...pinned.map(share),
  ].sort((a, b) => b.ads - a.ads || a.name.localeCompare(b.name, 'sv'))
  return { total: ads.length, shares: ads.length ? shares : [] }
}
