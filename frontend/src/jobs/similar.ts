/**
 * Ads like an opened one: the open ads whose technologies (features.json) overlap most with its own,
 * by Jaccard similarity, the role breaking ties. Pure, for the unit tests.
 */
import type { Row } from './model.ts'

export function similar(row: Row, rows: Row[], limit = 5, floor = 0.4): Row[] {
  const own = new Set(row.features ?? [])
  if (own.size < 2) return []
  return rows
    .filter(
      (r) =>
        r.ad.id !== row.ad.id &&
        !r.ad.duplicate_of &&
        !r.ad.removed_at &&
        !r.ad.expired &&
        r.features?.length,
    )
    .map((r) => {
      const shared = r.features!.filter((f) => own.has(f)).length
      const union = own.size + r.features!.length - shared
      const role = Number(
        Boolean(r.facts?.role && r.facts.role === row.facts?.role),
      )
      return { r, score: shared / union + role * 0.01 }
    })
    .filter((x) => x.score >= floor)
    .sort((a, b) => b.score - a.score || a.r.ad.id.localeCompare(b.r.ad.id))
    .slice(0, limit)
    .map((x) => x.r)
}
