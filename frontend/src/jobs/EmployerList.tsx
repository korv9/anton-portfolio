/** Employers as flat lines on a phone: open jobs, their seniority as a wall, and the jobs in place. */
import { useMemo } from 'react'
import { l } from '../i18n'
import { BrickArrow, toneCounts, Wall } from './BrickMarks'
import { FIRST, flipOpen, openOf } from './GroupWall'
import type { AdGroup } from './grouping'
import { JobLine, type LineProps } from './JobList'
import { num } from './labels'
import { expTone, type Row } from './model'
import { openUniqueVacancies } from './newMatches'
import type { Query } from './query'
import { useShown } from './useShown'

type Entry = {
  num: string
  name: string
  city: string
  industryLabel: string
  insolvency: boolean
}
type Props = Omit<LineProps, 'onMark'> & {
  entries: Entry[]
  /** Most open jobs first, by the number shown here. */
  byOpen: boolean
  rows: Row[]
  query: Query
  onQuery: (q: Query) => void
  onEmployer: (org: string) => void
  /** Every open job of the employer, in the map. */
  onAll: (org: string) => void
  empty: string
}

export default function EmployerList({
  entries,
  byOpen,
  rows,
  query,
  onQuery,
  onEmployer,
  onAll,
  empty,
  ...line
}: Props) {
  const [limit, more] = useShown('employers')
  const jobs = useMemo(() => {
    const out = new Map<string, { rows: Row[]; tones: AdGroup['tones'] }>()
    for (const row of openUniqueVacancies(rows)) {
      const org = row.ad.organisation_number
      if (!org) continue
      let at = out.get(org)
      if (!at)
        out.set(
          org,
          (at = {
            rows: [],
            tones: { junior: 0, mid: 0, senior: 0, student: 0, none: 0 },
          }),
        )
      at.rows.push(row)
      at.tones[expTone(row.facts)]++
    }
    return out
  }, [rows])
  const open = openOf(query)
  const ordered = useMemo(() => {
    const n = (e: Entry) => jobs.get(e.num)?.rows.length ?? 0
    return byOpen ? [...entries].sort((a, b) => n(b) - n(a)) : entries
  }, [entries, byOpen, jobs])
  if (!entries.length)
    return (
      <p className="mm-note" role="status">
        {empty}
      </p>
    )
  return (
    <>
      <p className="mm-bar mm-total" role="status">
        {num(entries.length)}{' '}
        {l(entries.length === 1 ? 'employer' : 'employers', 'arbetsgivare')}
      </p>
      <ul className="mm-groups">
        {ordered.slice(0, limit).map((e) => {
          const at = jobs.get(e.num)
          const unfolded = open.includes(e.num)
          return (
            <li key={e.num}>
              <button
                type="button"
                className="mm-group"
                data-group-key={e.num}
                aria-expanded={unfolded}
                onClick={() => onQuery(flipOpen(query, e.num))}
              >
                <span className="mm-group-name">{e.name}</span>
                <span className="mm-count">
                  {num(at?.rows.length ?? 0)}
                  <span className="visually-hidden">
                    {' '}
                    {l('open jobs', 'öppna jobb')}
                  </span>
                </span>
                <span className="mm-plus" aria-hidden="true" />
                {at ? (
                  <Wall tones={at.tones} rows={2} />
                ) : (
                  <span className="mm-group-note">
                    {l('No open jobs', 'Inga öppna jobb')}
                  </span>
                )}
              </button>
              {unfolded && (
                <div className="mm-group-jobs">
                  {at && (
                    <p className="mm-group-note">{toneCounts(at.tones)}</p>
                  )}
                  <p className="mm-group-note">
                    {[
                      e.industryLabel,
                      e.city,
                      e.insolvency &&
                        l('Insolvency notice', 'Uppgift om obestånd'),
                    ]
                      .filter(Boolean)
                      .join(' · ')}
                  </p>
                  {at && (
                    <ul className="mm-jobs">
                      {at.rows.slice(0, FIRST).map((row) => (
                        <JobLine
                          key={row.ad.id}
                          row={row}
                          {...line}
                          noEmployer
                        />
                      ))}
                    </ul>
                  )}
                  {at && at.rows.length > FIRST && (
                    <button
                      type="button"
                      className="mm-go"
                      onClick={() => onAll(e.num)}
                    >
                      {l(
                        `Show all ${num(at.rows.length)} jobs`,
                        `Visa alla ${num(at.rows.length)} jobb`,
                      )}{' '}
                      <BrickArrow />
                    </button>
                  )}
                  <button
                    type="button"
                    className="mm-go"
                    onClick={() => onEmployer(e.num)}
                  >
                    {l('Employer profile', 'Visa företagsprofil')}{' '}
                    <BrickArrow />
                  </button>
                </div>
              )}
            </li>
          )
        })}
      </ul>
      {entries.length > limit && (
        <button type="button" className="mm-more" onClick={more}>
          {l(
            `Show more (${num(entries.length - limit)} left)`,
            `Visa fler (${num(entries.length - limit)} kvar)`,
          )}
        </button>
      )}
    </>
  )
}
