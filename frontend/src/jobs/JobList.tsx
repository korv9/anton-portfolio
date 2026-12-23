/** Job ads as plain lines for a phone, each opening the ad inside the app. */
import { l } from '../i18n'
import { ToneMark, toneName } from './BrickMarks'
import { day, expTone, num } from './labels'
import type { Mine, Row } from './model'
import { stockholmDay } from './newMatches'
import { addDays } from './newJobs'
import { today } from './query'
import { stackFit } from './stack'
import { useShown } from './useShown'

/** How a job line is written, the same wherever it stands. */
export type LineProps = {
  stack: string[]
  href: (id: string) => string
  onOpen: (id: string) => void
  /** Left out while the full data is loading: the saved marks are not known yet. */
  onMark?: (id: string, mark: Mine | undefined) => void
  /** The employer is already named by the group. */
  noEmployer?: boolean
}

/** "Today", "Yesterday" or "12 Dec", in Sweden. */
export function shortDay(iso: string | null | undefined, now = today()) {
  const at = stockholmDay(iso)
  if (!at) return ''
  if (at === now) return l('Today', 'I dag')
  return at === addDays(now, -1) ? l('Yesterday', 'I går') : day(at)
}

function published({ ad }: Row) {
  if (ad.published) return shortDay(ad.published)
  // Without a publication date the day it was found is said to be just that.
  const found = shortDay(ad.first_seen)
  return (
    found && l(`Found ${found.toLowerCase()}`, `Hittad ${found.toLowerCase()}`)
  )
}

export function JobLine({
  row,
  when = published(row),
  time,
  stack,
  href,
  onOpen,
  onMark,
  noEmployer,
}: LineProps & {
  row: Row
  /** The date as written on the last line. */
  when?: string
  time?: string
}) {
  const { ad } = row
  const tone = expTone(row.facts)
  const saved = row.mine === 'saved'
  const have = stackFit(row, stack)?.have ?? []
  return (
    <li className="mm-job">
      <a
        href={href(ad.id)}
        data-ad-id={ad.id}
        onClick={(e) => {
          if (e.metaKey || e.ctrlKey || e.shiftKey) return
          e.preventDefault()
          onOpen(ad.id)
        }}
      >
        <span className="mm-job-title">{ad.headline}</span>
        <span className="mm-job-sub">
          {[
            !noEmployer && ad.employer,
            ad.municipality ?? ad.region ?? l('Sweden', 'Sverige'),
          ]
            .filter(Boolean)
            .join(' · ')}
        </span>
        <span className="mm-job-meta">
          <ToneMark tone={tone} />
          {[toneName(tone), when].filter(Boolean).join(' · ')}
        </span>
        {have.length > 0 && (
          <span className="mm-job-stack">{have.slice(0, 4).join(', ')}</span>
        )}
      </a>
      {time && <time className="mm-job-time">{time}</time>}
      {onMark && (
        <button
          type="button"
          className="mm-icon mm-save"
          aria-pressed={saved}
          aria-label={l(`Save ${ad.headline}`, `Spara ${ad.headline}`)}
          onClick={() => onMark(ad.id, saved ? undefined : 'saved')}
        >
          <svg viewBox="0 0 24 24" aria-hidden="true">
            <path d="M6 3h12v18l-6-5-6 5z" />
          </svg>
        </button>
      )}
    </li>
  )
}

export default function JobList({
  rows,
  ...line
}: LineProps & { rows: Row[] }) {
  const [limit, more] = useShown('jobs')
  return (
    <>
      <ul className="mm-jobs">
        {rows.slice(0, limit).map((row) => (
          <JobLine key={row.ad.id} row={row} {...line} />
        ))}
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
