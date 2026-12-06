/**
 * Watch employers (`#jobs?tab=upcoming`): Upcoming jobs (WatchJobs: verified career-board positions
 * and the model's signals, kept apart) and New contracts (AwardsFeed: TED awards, placed where they
 * are performed). Both read the role and place of the board's entry (ScopeBar) and the period
 * (`days`, 30, 90 or 365; 90 by default), all in the address.
 */
import { useState } from 'react'
import { l } from '../i18n'
import { loaded, useJson } from '../useJson'
import AwardsFeed from './AwardsFeed'
import type { Employers, Organisations, Signals } from './model'
import { PERIODS, type Query } from './query'
import { stackOf } from './stack'
import TeamSignals from './TeamSignals'
import WatchJobs from './WatchJobs'

type Props = {
  query: Query
  onQuery: (q: Query, push?: boolean) => void
  counties: Map<string, string>
  onEmployer: (number: string) => void
}
type View = 'jobs' | 'contracts' | 'team'
const VIEWS: [View, [string, string]][] = [
  ['jobs', ['Upcoming jobs', 'Kommande jobb']],
  ['contracts', ['New contracts', 'Nya kontrakt']],
  ['team', ['Team building', 'Bygger team']],
]

export default function Upcoming({
  query,
  onQuery,
  counties,
  onEmployer,
}: Props) {
  const orgFile = useJson<Organisations>('job-assistant/organisations.json')
  const orgs = loaded(orgFile)
  const signals = loaded(useJson<Signals>('job-assistant/signals.json'))
  const employers = loaded(useJson<Employers>('job-assistant/employers.json'))
  const [view, setView] = useState<View>('jobs')
  if (orgFile === null)
    return (
      <p className="ja-empty" role="status">
        {l('Loading…', 'Laddar…')}
      </p>
    )
  if (!orgs)
    return (
      <p className="ja-empty" role="status">
        {l(
          'The employers could not be read.',
          'Arbetsgivarna gick inte att läsa.',
        )}
      </p>
    )
  const days = Number(query.days || '90')
  const since = new Date(Date.parse(orgs.generated_at) - days * 86_400_000)
    .toISOString()
    .slice(0, 10)
  return (
    <section className="ja-upcoming" aria-labelledby="ja-upcoming-title">
      <div className="ja-watch-bar">
        <h2 id="ja-upcoming-title" className="visually-hidden">
          {l('Watch employers', 'Bevaka arbetsgivare')}
        </h2>
        <nav className="ja-view" aria-label={l('View', 'Vy')}>
          {VIEWS.map(([v, name]) => (
            <button
              key={v}
              type="button"
              className="ja-tab"
              aria-pressed={view === v}
              onClick={() => setView(v)}
            >
              {l(name[0], name[1])}
            </button>
          ))}
        </nav>
        <label className="ja-period-pick">
          <span className="ja-label">{l('Period', 'Period')}</span>
          <select
            value={query.days || '90'}
            onChange={(e) =>
              onQuery(
                {
                  ...query,
                  days: e.target.value === '90' ? '' : e.target.value,
                },
                true,
              )
            }
          >
            {PERIODS.map((p) => (
              <option key={p} value={p}>
                {l(`Last ${p} days`, `Senaste ${p} dagarna`)}
              </option>
            ))}
          </select>
        </label>
      </div>
      {view === 'jobs' ? (
        <WatchJobs
          query={query}
          orgs={orgs}
          signals={signals}
          employers={employers}
          counties={counties}
          since={since}
          onEmployer={onEmployer}
        />
      ) : view === 'contracts' ? (
        <AwardsFeed
          orgs={orgs}
          stack={stackOf(query.stack)}
          query={query}
          counties={counties}
          since={since}
          onEmployer={onEmployer}
        />
      ) : (
        <TeamSignals since={since} onEmployer={onEmployer} />
      )}
    </section>
  )
}
