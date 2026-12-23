/** Job ads as compact bricks for a phone: a page at a time, each opening the ad inside the app. */
import { l } from '../i18n'
import BrickCard from './BrickCard'
import { day, expTone, num } from './labels'
import type { Mine, Row } from './model'
import { stackFit } from './stack'
import { useShown } from './useShown'

function yearsOf(row: Row): string {
  const { years_min: min, years_max: max, years } = row.facts ?? {}
  if (min != null && max != null)
    return min === max ? `${min}` : `${min}–${max}`
  if (min != null || years != null) return `${min ?? years}+`
  return ''
}

type Props = {
  rows: Row[]
  stack: string[]
  href: (id: string) => string
  onOpen: (id: string) => void
  /** Left out while the full data is loading: the saved marks are not known yet. */
  onMark?: (id: string, mark: Mine | undefined) => void
}

export default function JobList({ rows, stack, href, onOpen, onMark }: Props) {
  const [limit, more] = useShown('jobs')
  const chosen = new Set(stack)
  return (
    <>
      <ul className="mm-jobs">
        {rows.slice(0, limit).map((row) => {
          const { ad } = row
          const fit = stackFit(row, stack)
          const skills = row.features ?? []
          const saved = row.mine === 'saved'
          const years = yearsOf(row)
          return (
            <li key={ad.id}>
              <BrickCard
                tone={expTone(row.facts)}
                title={ad.headline}
                subtitle={`${ad.employer} · ${ad.municipality ?? ad.region ?? l('Sweden', 'Sverige')}`}
                tags={[
                  ...skills.filter((s) => chosen.has(s)),
                  ...skills.filter((s) => !chosen.has(s)),
                ].slice(0, 3)}
                matchedTags={chosen.size ? chosen : undefined}
                meta={[
                  day(ad.published),
                  fit?.have.length &&
                    l(
                      `${fit.have.length} of ${skills.length} technologies`,
                      `${fit.have.length} av ${skills.length} tekniker`,
                    ),
                ]
                  .filter(Boolean)
                  .join(' · ')}
                metric={years || undefined}
                metricUnit={years ? l('y', 'år') : undefined}
                href={href(ad.id)}
                onClick={(e) => {
                  if (e.metaKey || e.ctrlKey || e.shiftKey) return
                  e.preventDefault()
                  onOpen(ad.id)
                }}
              />
              {onMark && (
                <button
                  type="button"
                  className="mm-save"
                  aria-pressed={saved}
                  aria-label={l(`Save ${ad.headline}`, `Spara ${ad.headline}`)}
                  onClick={() => onMark(ad.id, saved ? undefined : 'saved')}
                >
                  <svg viewBox="0 0 24 24" width="20" height="20" aria-hidden>
                    <path d="M6 3h12v18l-6-5-6 5z" />
                  </svg>
                </button>
              )}
            </li>
          )
        })}
      </ul>
      {rows.length > limit && (
        <button type="button" className="mm-more" onClick={more}>
          {l(
            `Show more (${num(rows.length - limit)} left)`,
            `Visa fler (${num(rows.length - limit)} kvar)`,
          )}
        </button>
      )}
    </>
  )
}
