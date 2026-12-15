/**
 * Watch employers (`#jobbricks?tab=upcoming`): floating EditorialRail on the left +
 * grouped jobBricks walls on the right for Career boards, Hiring signals, New contracts,
 * and Team building.
 */
import { useMemo, useState } from 'react'
import { l } from '../i18n'
import { loaded, useJson } from '../useJson'
import AwardsFeed from './AwardsFeed'
import {
  EditorialRail,
  RailField,
  RailInline,
  RailLegend,
  RailList,
  RailOption,
  RailSection,
  type LegendItem,
} from './EditorialRail'
import type { Employers, Organisations, Signals } from './model'
import { PERIODS, type Query } from './query'
import {
  ALL_SWEDEN,
  DEFAULT_PLACE,
  PROFILE_KEYS,
  PROFILES,
  type Profile,
} from './scope'
import { stackOf } from './stack'
import TeamSignals from './TeamSignals'
import WatchJobs from './WatchJobs'

type Props = {
  query: Query
  onQuery: (q: Query, push?: boolean) => void
  counties: Map<string, string>
  onEmployer: (number: string) => void
}
type View = 'jobs' | 'signals' | 'contracts' | 'team'
const VIEWS: [View, [string, string]][] = [
  ['jobs', ['Career boards', 'Karriärsidor']],
  ['signals', ['Hiring signals', 'Rekryteringssignaler']],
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

  const topPlaces = useMemo(() => {
    const uniqueCounties = [...new Set(counties.values())].sort((a, b) =>
      a.localeCompare(b, 'sv'),
    )
    return uniqueCounties
  }, [counties])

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
  const hasFilters = Boolean(
    query.role ||
    (query.place && query.place !== ALL_SWEDEN) ||
    (query.days && query.days !== '90'),
  )

  const legendItems: LegendItem[] =
    view === 'jobs'
      ? [
          {
            tone: 'junior',
            label: l('Seen ≤ 7 days ago', 'Sedd ≤ 7 dagar sedan'),
          },
          {
            tone: 'mid',
            label: l('Seen 8–30 days ago', 'Sedd 8–30 dagar sedan'),
          },
          { tone: 'none', label: l('Older (> 30 days)', 'Äldre (> 30 dagar)') },
        ]
      : view === 'signals'
        ? [
            {
              tone: 'junior',
              label: l('High chance (70%+)', 'Hög chans (70%+)'),
            },
            { tone: 'mid', label: l('Medium (45–69%)', 'Medel (45–69%)') },
            { tone: 'none', label: l('Lower (< 45%)', 'Lägre (< 45%)') },
          ]
        : view === 'contracts'
          ? [
              {
                tone: 'junior',
                label: l('Matches your stack', 'Matchar din stack'),
              },
              {
                tone: 'mid',
                label: l('Recent TED award', 'Nytt TED-kontrakt'),
              },
              { tone: 'none', label: l('Other award', 'Övrigt kontrakt') },
            ]
          : [
              {
                tone: 'junior',
                label: l('New (≤ 14 days)', 'Ny (≤ 14 dagar)'),
              },
              {
                tone: 'mid',
                label: l('Recent (15–45 days)', 'Nyligen (15–45 dagar)'),
              },
              {
                tone: 'none',
                label: l('Older (> 45 days)', 'Äldre (> 45 dagar)'),
              },
            ]

  return (
    <section
      className="ja-upcoming jb-rail-layout"
      aria-labelledby="ja-upcoming-title"
    >
      <h2 id="ja-upcoming-title" className="visually-hidden">
        {l('Watch employers', 'Bevaka arbetsgivare')}
      </h2>

      <EditorialRail
        title={l('Upcoming', 'Kommande')}
        ariaLabel={l('Upcoming filters', 'Filter för kommande')}
        footer={l(`Last ${days} days`, `Senaste ${days} dagarna`)}
        onReset={
          hasFilters
            ? () =>
                onQuery(
                  { ...query, role: '', place: ALL_SWEDEN, days: '' },
                  true,
                )
            : undefined
        }
      >
        <RailSection title={l('View', 'Vy')}>
          <RailList>
            {VIEWS.map(([v, name]) => (
              <RailOption
                key={v}
                large
                active={view === v}
                onClick={() => setView(v)}
              >
                {l(name[0], name[1])}
              </RailOption>
            ))}
          </RailList>
          <RailLegend items={legendItems} />
        </RailSection>

        <RailSection title={l('Period', 'Period')}>
          <RailInline>
            {PERIODS.map((p) => (
              <RailOption
                key={p}
                active={(query.days || '90') === p}
                onClick={() =>
                  onQuery({ ...query, days: p === '90' ? '' : p }, true)
                }
              >
                {p}d
              </RailOption>
            ))}
          </RailInline>
        </RailSection>

        <RailSection title={l('Filter by', 'Filtrera')}>
          <RailField label={l('Role', 'Roll')}>
            <select
              className="jm-ed-select"
              aria-label={l('Filter by role', 'Filtrera efter roll')}
              value={query.role}
              onChange={(e) =>
                onQuery({ ...query, role: e.target.value }, true)
              }
            >
              <option value="">{l('Every role', 'Alla roller')}</option>
              {PROFILE_KEYS.map((k: Profile) => (
                <option key={k} value={k}>
                  {l(PROFILES[k].names[0], PROFILES[k].names[1])}
                </option>
              ))}
            </select>
          </RailField>

          <RailField label={l('Place', 'Plats')}>
            <select
              className="jm-ed-select"
              aria-label={l('Filter by place', 'Filtrera efter plats')}
              value={query.place === ALL_SWEDEN ? '' : query.place}
              onChange={(e) =>
                onQuery(
                  {
                    ...query,
                    place: e.target.value === '' ? ALL_SWEDEN : e.target.value,
                  },
                  true,
                )
              }
            >
              <option value="">{l('All of Sweden', 'Hela Sverige')}</option>
              {topPlaces.map((c) => (
                <option key={c} value={c === DEFAULT_PLACE ? '' : c}>
                  {c}
                </option>
              ))}
            </select>
          </RailField>
        </RailSection>
      </EditorialRail>

      {view === 'team' ? (
        <TeamSignals since={since} onEmployer={onEmployer} />
      ) : view === 'jobs' || view === 'signals' ? (
        <WatchJobs
          mode={view}
          query={query}
          orgs={orgs}
          signals={signals}
          employers={employers}
          counties={counties}
          since={since}
          onEmployer={onEmployer}
        />
      ) : (
        <AwardsFeed
          orgs={orgs}
          stack={stackOf(query.stack)}
          query={query}
          counties={counties}
          since={since}
          onEmployer={onEmployer}
        />
      )}
    </section>
  )
}
