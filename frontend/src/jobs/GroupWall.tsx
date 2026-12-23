/**
 * The brick map on a phone: one line per group with its exact count and a miniature wall in the
 * seniority colours below it. A group unfolds its first jobs in place.
 */
import { useMemo } from 'react'
import { l } from '../i18n'
import {
  BrickArrow,
  ToneMark,
  toneCounts,
  toneName,
  TONES,
  Wall,
} from './BrickMarks'
import { flip, TONE_LEVEL, type Counts } from './FilterRows'
import { MISSING_GROUP, type AdGroup, type GroupDim } from './grouping'
import { JobLine, type LineProps } from './JobList'
import { num } from './labels'
import type { ExpTone, Row } from './model'
import { levelsOf, type Query } from './query'
import { roleKeyOf, roleName } from './roles'
import { useShown } from './useShown'

export const FIRST = 5
const decode = (key: string) => {
  try {
    return decodeURIComponent(key)
  } catch {
    return key
  }
}
/** Unfolded keys of the address, encoded: an employer's name may hold the "|" between them. */
export const openOf = (q: Query) =>
  q.open.split('|').filter(Boolean).map(decode)
export const flipOpen = (q: Query, key: string): Query => {
  const open = openOf(q)
  return {
    ...q,
    open: (open.includes(key) ? open.filter((k) => k !== key) : [...open, key])
      .map(encodeURIComponent)
      .join('|'),
  }
}

/** The colour key, which also filters on level. */
export function Legend({
  query,
  onQuery,
  counts,
}: {
  query: Query
  onQuery: (q: Query) => void
  counts: Counts
}) {
  const levels = levelsOf(query.level)
  return (
    <div
      className="mm-legend"
      role="group"
      aria-label={l('Filter by level', 'Filtrera på nivå')}
      data-filtering={levels.length > 0 || undefined}
    >
      {TONES.map(([tone, name]) => {
        const level = TONE_LEVEL[tone]
        const n = counts?.level.get(level) ?? 0
        return (
          <button
            key={tone}
            type="button"
            aria-pressed={levels.includes(level)}
            onClick={() => onQuery({ ...query, level: flip(levels, level) })}
          >
            <ToneMark tone={tone} />
            <span>{l(...name)}</span>
            {counts && (
              <span className="visually-hidden">
                {' '}
                {num(n)} {l('jobs', 'jobb')}
              </span>
            )}
          </button>
        )
      })}
    </div>
  )
}

const toneOf = (g: AdGroup): ExpTone =>
  g.key === MISSING_GROUP ? 'none' : (g.key as ExpTone)

/** Grouped by level every wall would be one colour, so it shows the level's share of all jobs. */
function LevelShare({ group, total }: { group: AdGroup; total: number }) {
  const roles = useMemo(() => {
    const n = new Map<string, number>()
    for (const r of group.rows) {
      const k = roleKeyOf(r)
      if (k !== MISSING_GROUP) n.set(k, (n.get(k) ?? 0) + 1)
    }
    return [...n].sort((a, b) => b[1] - a[1]).slice(0, 3)
  }, [group])
  const share = Math.round((group.count / total) * 100)
  return (
    <>
      <span className="mm-share">
        <span
          data-tone={toneOf(group)}
          style={{ width: `${Math.max(1, share)}%` }}
        />
      </span>
      <span className="mm-group-note">
        {l(`${share}% of the jobs`, `${share} % av jobben`)}
        {roles.length > 0 && ` · ${roles.map(([k]) => roleName(k)).join(', ')}`}
      </span>
    </>
  )
}

type Props = LineProps & {
  groups: AdGroup[]
  dim: GroupDim
  /** The filtered jobs in the reader's order. */
  rows: Row[]
  query: Query
  onQuery: (q: Query) => void
  onAll: (key: string) => void
  onEmployer: (org: string) => void
  /** All open jobs per organisation, whatever the filters. */
  openAt: Map<string, number> | null
}

export default function GroupWall({
  groups,
  dim,
  rows,
  query,
  onQuery,
  onAll,
  onEmployer,
  openAt,
  ...line
}: Props) {
  const [limit, more] = useShown('groups')
  const ordered = useMemo(
    () => [
      ...groups.filter((g) => g.key !== MISSING_GROUP),
      ...groups.filter((g) => g.key === MISSING_GROUP),
    ],
    [groups],
  )
  const open = openOf(query)
  // The jobs of the unfolded groups only, in the filtered order and not the group's own.
  const first = useMemo(() => {
    const out = new Map<string, Row[]>()
    for (const g of groups) {
      if (!open.includes(g.key)) continue
      const members = new Set(g.rows)
      const jobs: Row[] = []
      for (const r of rows) {
        if (members.has(r)) jobs.push(r)
        if (jobs.length === FIRST) break
      }
      out.set(g.key, jobs)
    }
    return out
  }, [groups, rows, query.open])
  return (
    <>
      <ul className="mm-groups">
        {ordered.slice(0, limit).map((g) => {
          const jobs = first.get(g.key)
          const all = dim === 'employer' ? openAt?.get(g.key) : undefined
          return (
            <li key={g.key}>
              <button
                type="button"
                className="mm-group"
                data-group-key={g.key}
                data-group-count={g.count}
                aria-expanded={Boolean(jobs)}
                onClick={() => onQuery(flipOpen(query, g.key))}
              >
                <span className="mm-group-name">
                  {dim === 'seniority' ? toneName(toneOf(g)) : g.label}
                </span>
                <span className="mm-count">
                  {num(g.count)}
                  <span className="visually-hidden"> {l('jobs', 'jobb')}</span>
                </span>
                <span className="mm-plus" aria-hidden="true" />
                {dim === 'seniority' ? (
                  <LevelShare group={g} total={rows.length} />
                ) : (
                  <Wall tones={g.tones} />
                )}
              </button>
              {jobs && (
                <div className="mm-group-jobs">
                  {dim !== 'seniority' && (
                    <p className="mm-group-note">{toneCounts(g.tones)}</p>
                  )}
                  {all != null && all > g.count && (
                    <p className="mm-group-note">
                      {l(
                        `${num(g.count)} match your filters, ${num(all)} open in total`,
                        `${num(g.count)} matchar dina filter, ${num(all)} öppna totalt`,
                      )}
                    </p>
                  )}
                  <ul className="mm-jobs">
                    {jobs.map((row) => (
                      <JobLine
                        key={row.ad.id}
                        row={row}
                        {...line}
                        noEmployer={dim === 'employer'}
                      />
                    ))}
                  </ul>
                  {g.count > FIRST && (
                    <button
                      type="button"
                      className="mm-go"
                      onClick={() => onAll(g.key)}
                    >
                      {l(
                        `Show all ${num(g.count)} jobs`,
                        `Visa alla ${num(g.count)} jobb`,
                      )}{' '}
                      <BrickArrow />
                    </button>
                  )}
                  {dim === 'employer' && /^\d{10}$/.test(g.key) && (
                    <button
                      type="button"
                      className="mm-go"
                      onClick={() => onEmployer(g.key)}
                    >
                      {l('Employer profile', 'Visa företagsprofil')}{' '}
                      <BrickArrow />
                    </button>
                  )}
                </div>
              )}
            </li>
          )
        })}
      </ul>
      {groups.length > limit && (
        <button type="button" className="mm-more" onClick={more}>
          {l(
            `Show more groups (${num(groups.length - limit)} left)`,
            `Visa fler grupper (${num(groups.length - limit)} kvar)`,
          )}
        </button>
      )}
      {dim !== 'seniority' && (
        <p className="mm-foot">
          {l(
            'Small groups have one brick per job. In larger groups the wall shows shares.',
            'Små grupper har en bricka per jobb. I större grupper visar muren andelar.',
          )}
        </p>
      )}
    </>
  )
}
