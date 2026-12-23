/** New jobs: the newest ads per Swedish day, a few at a time. The rules are in newJobs.ts. */
import { currentLocale, l } from '../i18n'
import Dropdown from '../ui/Dropdown'
import { BrickArrow, Chevron, Wall } from './BrickMarks'
import { Option } from './FilterRows'
import { flipOpen, openOf } from './GroupWall'
import { JobLine, shortDay, type LineProps } from './JobList'
import { num } from './labels'
import { addDays, type Cutoff, type Dated, type Feed } from './newJobs'
import type { Query } from './query'

const FIRST = 5
const UNDATED = 'undated'
type Choice = [string, [string, string]]
const FEEDS: Choice[] = [
  ['', ['All jobs', 'Alla jobb']],
  ['mine', ['Match my choices', 'Matchar mina val']],
  ['stack', ['Match my stack', 'Matchar min techstack']],
]
const PERIODS: Choice[] = [
  ['visit', ['Since my last visit', 'Sedan mitt senaste besök']],
  ['1', ['Last 24 hours', 'Senaste 24 timmarna']],
  ['', ['Last 7 days', 'Senaste 7 dagarna']],
  ['30', ['Last 30 days', 'Senaste 30 dagarna']],
]

function dayName(day: string, today: string) {
  if (day === today) return l('Today', 'I dag')
  if (day === addDays(today, -1)) return l('Yesterday', 'I går')
  const name = new Date(day + 'T12:00:00Z').toLocaleDateString(
    currentLocale() === 'sv' ? 'sv-SE' : 'en-GB',
    { weekday: 'long', day: 'numeric', month: 'long' },
  )
  return name[0].toUpperCase() + name.slice(1)
}

type Props = LineProps & {
  feed: Feed
  query: Query
  onQuery: (q: Query) => void
  /** Choosing whose jobs may need the saved choices, so the page handles it. */
  onFeed: (feed: string) => void
  today: string
  cutoff: Cutoff | null
  onReviewed: () => void
  /** Why the jobs cannot be shown, or empty. */
  problem: string
}

export default function NewJobsFeed({
  feed,
  query,
  onQuery,
  onFeed,
  today,
  cutoff,
  onReviewed,
  problem,
  ...line
}: Props) {
  const open = openOf(query)
  const menu = (
    label: string,
    choices: Choice[],
    value: string,
    pick: (v: string) => void,
    align?: 'end',
  ) => {
    const now = l(...choices.find(([k]) => k === value)![1])
    return (
      <Dropdown
        className="mm-menu"
        align={align}
        name={`${now}, ${label}`}
        label={
          <>
            <span>{now}</span> <Chevron />
          </>
        }
      >
        {(close) =>
          choices.map(([k, name]) => (
            <Option
              key={k}
              on={k === value}
              onClick={() => {
                close()
                pick(k)
              }}
            >
              {l(...name)}
            </Option>
          ))
        }
      </Dropdown>
    )
  }
  const list = (key: string, rows: Dated[]) => {
    const all = open.includes(key) || rows.length <= FIRST
    return (
      <>
        <ul className="mm-jobs">
          {(all ? rows : rows.slice(0, FIRST)).map(({ row, time, kind }) => (
            <JobLine
              key={row.ad.id}
              row={row}
              time={time}
              when={
                kind === 'found'
                  ? undefined
                  : kind === 'republished'
                    ? l(
                        `Published again ${shortDay(row.ad.published, today).toLowerCase()}`,
                        `Publicerad igen ${shortDay(row.ad.published, today).toLowerCase()}`,
                      )
                    : ''
              }
              {...line}
              onMark={undefined}
            />
          ))}
        </ul>
        {!all && (
          <button
            type="button"
            className="mm-go"
            onClick={() => onQuery(flipOpen(query, key))}
          >
            {l(
              `Show all ${num(rows.length)} jobs`,
              `Visa alla ${num(rows.length)} jobb`,
            )}{' '}
            <BrickArrow />
          </button>
        )}
      </>
    )
  }
  const firstVisit = query.since === 'visit' && !cutoff
  return (
    <div className="mm-feed">
      <div className="mm-bar">
        {menu(l('jobs shown', 'jobb som visas'), FEEDS, query.feed, onFeed)}
        {menu(
          l('period', 'period'),
          PERIODS,
          query.since,
          (since) => onQuery({ ...query, since }),
          'end',
        )}
      </div>
      {query.feed === 'stack' && !line.stack.length ? (
        <p className="mm-note" role="status">
          {l(
            'You have not saved a stack yet. ',
            'Du har ingen sparad techstack. ',
          )}
          <a href="#jobbricks?tab=profile">
            {l('Add it on your profile', 'Lägg till den i din profil')}
          </a>
        </p>
      ) : firstVisit ? (
        <p className="mm-note" role="status">
          {l(
            'This is your first visit in this browser. Next time, the jobs that have arrived since then are shown here.',
            'Det här är ditt första besök i den här webbläsaren. Nästa gång visas jobben som kommit sedan dess.',
          )}
        </p>
      ) : !feed.total ? (
        <p className="mm-note" role="status">
          {problem ||
            l('No new jobs in this period.', 'Inga nya jobb under perioden.')}
        </p>
      ) : null}
      {feed.days.map(({ day, rows, tones }) => (
        <section key={day} aria-labelledby={`mm-day-${day}`}>
          <h2 className="mm-day" id={`mm-day-${day}`}>
            {dayName(day, today)}{' '}
            <span className="mm-count">
              {num(rows.length)} {l(rows.length === 1 ? 'job' : 'jobs', 'jobb')}
            </span>
          </h2>
          <Wall tones={tones} rows={1} />
          {list(day, rows)}
        </section>
      ))}
      {feed.undated.length > 0 && (
        <section aria-labelledby="mm-day-undated">
          <h2 className="mm-day" id="mm-day-undated">
            {l('No publication date', 'Utan publiceringsdatum')}{' '}
            <span className="mm-count">
              {num(feed.undated.length)}{' '}
              {l(feed.undated.length === 1 ? 'job' : 'jobs', 'jobb')}
            </span>
          </h2>
          <p className="mm-group-note">
            {l(
              'Found on career pages in this period. They may have been open for longer.',
              'Hittade på karriärsidor under perioden. De kan ha legat ute längre.',
            )}
          </p>
          {list(UNDATED, feed.undated)}
        </section>
      )}
      {query.since === 'visit' && cutoff && feed.total > 0 && (
        <button type="button" className="mm-text" onClick={onReviewed}>
          {l('Mark all as seen', 'Markera alla som sedda')}
        </button>
      )}
    </div>
  )
}
