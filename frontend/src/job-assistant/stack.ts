/**
 * The reader's own stack: the technologies they pick from features.json, kept in the address
 * (`?stack=Python,SQL`) and on the device. An ad's fit is how many of the technologies it names
 * the stack covers, said as a count ("4 of 6"), never a percentage. Pure, for the unit tests.
 */
import type { FitClass, Row } from './model.ts'

export type StackFit = {
  class: FitClass
  have: string[]
  missing: string[]
  score?: number
}

export const stackOf = (value: string) =>
  value
    .split(',')
    .map((s) => s.trim())
    .filter(Boolean)

/**
 * strong: at least two of the ad's technologies and three quarters of them; possible: half;
 * stretch: at least one; outside: none. An ad that names no technology has no fit.
 */
export function stackFit(row: Row, stack: string[]): StackFit | undefined {
  const asked = row.features ?? []
  if (stack.length === 0 || asked.length === 0) return undefined
  const mine = new Set(stack)
  const have = asked.filter((f) => mine.has(f))
  const missing = asked.filter((f) => !mine.has(f))
  const required = new Set(row.required ?? row.facts?.required ?? [])
  const weight = (f: string) => (required.size > 0 && required.has(f) ? 2 : 1)
  const totalWeight = asked.reduce((sum, f) => sum + weight(f), 0)
  const haveWeight = have.reduce((sum, f) => sum + weight(f), 0)
  const share = haveWeight / totalWeight
  const fit: FitClass =
    have.length >= 2 && share >= 0.75
      ? 'strong'
      : share >= 0.5
        ? 'possible'
        : have.length > 0
          ? 'stretch'
          : 'outside'
  return { class: fit, have, missing, score: haveWeight }
}

export const good = (fit?: StackFit) =>
  fit?.class === 'strong' || fit?.class === 'possible'

/** The technologies that, added to the stack, would make the most ads a good fit, with that count. */
export function nextToLearn(
  rows: Row[],
  stack: string[],
  limit = 8,
): [string, number][] {
  const gain = new Map<string, number>()
  for (const r of rows) {
    const fit = stackFit(r, stack)
    if (!fit || good(fit)) continue
    for (const f of fit.missing)
      if (good(stackFit(r, [...stack, f]))) gain.set(f, (gain.get(f) ?? 0) + 1)
  }
  return [...gain]
    .sort((a, b) => b[1] - a[1] || a[0].localeCompare(b[0]))
    .slice(0, limit)
}
