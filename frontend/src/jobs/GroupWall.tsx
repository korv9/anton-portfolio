/**
 * The brick map on a phone: one wide brick per group with its live count and a miniature wall in
 * the seniority colours of the desktop map. The miniature shows shares; the number is the count.
 */
import { useMemo } from 'react'
import { l } from '../i18n'
import { miniBricks, MISSING_GROUP, type AdGroup } from './grouping'
import { num } from './labels'
import type { ExpTone } from './model'
import { isStackMatch } from './newMatches'
import { useShown } from './useShown'

const COLUMNS = 16
const CAP = COLUMNS * 3

/** One path per colour, so a wall of 48 bricks is at most four elements. */
function Wall({ tones }: { tones: AdGroup['tones'] }) {
  const paths = useMemo(() => {
    let at = 0
    return Object.entries(miniBricks(tones, CAP)).map(([tone, n]) => {
      let d = ''
      for (let i = 0; i < n; i++, at++) {
        const line = Math.floor(at / COLUMNS)
        d += `M${(at % COLUMNS) * 20 + (line % 2) * 10} ${line * 7}h18v5h-18z`
      }
      return [tone as ExpTone, d] as const
    })
  }, [tones])
  const total = Object.values(tones).reduce((a, b) => a + b, 0)
  const lines = Math.min(3, Math.ceil(total / COLUMNS))
  return (
    <svg
      className="mm-wall"
      viewBox={`0 0 328 ${lines * 7 - 2}`}
      aria-hidden="true"
    >
      {paths.map(
        ([tone, d]) => d && <path key={tone} data-tone={tone} d={d} />,
      )}
    </svg>
  )
}

export const TONE_NAMES: [ExpTone, [string, string]][] = [
  ['junior', ['Junior', 'Junior']],
  ['mid', ['Mid', 'Medel']],
  ['senior', ['Senior', 'Senior']],
  ['none', ['Not specified', 'Ej angivet']],
]

type Props = {
  groups: AdGroup[]
  stack: string[]
  onOpen: (key: string) => void
}

export default function GroupWall({ groups, stack, onOpen }: Props) {
  const [limit, more] = useShown('groups')
  const ordered = useMemo(
    () => [
      ...groups.filter((g) => g.key !== MISSING_GROUP),
      ...groups.filter((g) => g.key === MISSING_GROUP),
    ],
    [groups],
  )
  const shown = ordered.slice(0, limit)
  const matches = useMemo(
    () =>
      stack.length
        ? shown.map((g) => g.rows.filter((r) => isStackMatch(r, stack)).length)
        : [],
    [groups, limit, stack],
  )
  return (
    <>
      <p className="mm-legend">
        {TONE_NAMES.map(([tone, name]) => (
          <span key={tone} data-tone={tone}>
            {l(...name)}
          </span>
        ))}
      </p>
      <ul className="mm-groups">
        {shown.map((g, i) => (
          <li key={g.key}>
            <button
              type="button"
              className="mm-group"
              data-group-key={g.key}
              data-group-count={g.count}
              onClick={() => onOpen(g.key)}
            >
              <span className="mm-group-name">{g.label}</span>
              <span className="mm-group-count">
                {num(g.count)}
                <span className="visually-hidden"> {l('jobs', 'jobb')}</span>
              </span>
              <span className="mm-group-go" aria-hidden="true">
                ›
              </span>
              <Wall tones={g.tones} />
              {matches[i] > 0 && (
                <span className="mm-group-match">
                  {l(
                    `${num(matches[i])} match your stack`,
                    `${num(matches[i])} matchar din stack`,
                  )}
                </span>
              )}
            </button>
          </li>
        ))}
      </ul>
      {groups.length > limit && (
        <button type="button" className="mm-more" onClick={more}>
          {l(
            `Show more groups (${num(groups.length - limit)} left)`,
            `Visa fler grupper (${num(groups.length - limit)} kvar)`,
          )}
        </button>
      )}
    </>
  )
}
