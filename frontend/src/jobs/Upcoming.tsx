/**
 * Watch employers (`#jobbricks?tab=upcoming`): floating EditorialRail on the left +
 * grouped jobBricks walls on the right for Career boards, Hiring signals, New contracts,
 * and Team building.
 */
import { useMemo, useState } from 'react'
import { l } from '../i18n'
import { loaded, useJson } from '../useJson'
import AwardsFeed from './AwardsFeed'
import { ContractPreview, EmployerPreview } from './BrickLightbox'
import { useEmployerIndex } from './useEmployerIndex'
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
import type { Employers, Organisations, Row, Signals } from './model'
import { PERIODS, type Query } from './query'
import { ROLE_KEYS, roleName, rolesOf } from './roles'
import { ALL_SWEDEN } from './scope'
import { stackOf } from './stack'
import TeamSignals from './TeamSignals'
import UpcomingDetail from './UpcomingDetail'
import WatchJobs from './WatchJobs'

export type UpcomingView = 'jobs' | 'signals' | 'contracts' | 'team'

type Props = {
  query: Query
  onQuery: (q: Query, push?: boolean) => void
  counties: Map<string, string>
  rows: Row[]
  view: UpcomingView
  onView: (v: UpcomingView) => void
  selectedItem?: string
  backLabel?: string
  onOpenItem: (item: string) => void
  onBackFromItem: () => void
  onEmployer: (number: string) => void
  onOpenAd: (id: string) => void
  onExploreJobs: (orgNumber: string) => void
}
const VIEWS: [UpcomingView, [string, string]][] = [
  ['jobs', ['Career boards', 'Karriärsidor']],
  ['signals', ['Hiring signals', 'Rekryteringssignaler']],
  ['contracts', ['New contracts', 'Nya kontrakt']],
  ['team', ['Team building', 'Bygger team']],
]

export default function Upcoming({
  query,
  onQuery,
  counties,
  rows,
  view,
  onView,
  selectedItem,
  backLabel,
  onOpenItem,
  onBackFromItem,
  onEmployer,
  onOpenAd,
  onExploreJobs,
}: Props) {
  const orgFile = useJson<Organisations>('job-assistant/organisations.json')
  const orgs = loaded(orgFile)
  const signalsFile = useJson<Signals>('job-assistant/signals.json')
  const signals = loaded(signalsFile)
  const employers = loaded(useJson<Employers>('job-assistant/employers.json'))
  const { index: employerIndex } = useEmployerIndex()
  const [preview, setPreview] = useState<
    | { kind: 'contract'; pubNum: string; orgId: string }
    | { kind: 'employer'; orgId: string }
    | null
  >(null)
  const chosenStack = useMemo(
    () => new Set(stackOf(query.stack)),
    [query.stack],
  )

  const topPlaces = useMemo(() => {
    const uniqueCounties = [...new Set(counties.values())].sort((a, b) =>
      a.localeCompare(b, 'sv'),
    )
    return uniqueCounties
  }, [counties])

  if (
    orgFile === null ||
    (selectedItem?.startsWith('signal::') && signalsFile === null)
  )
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
                label: l(
                  'Single-winner contract',
                  'Direktkontrakt (ensam vinnare)',
                ),
              },
              {
                tone: 'mid',
                label: l(
                  'Framework & multi-winner',
                  'Ramavtal & flera leverantörer',
                ),
              },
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

  if (selectedItem) {
    return (
      <div className="jm-detail-overlay">
        <UpcomingDetail
          item={selectedItem}
          orgs={orgs}
          employers={employers ?? undefined}
          signals={signals ?? undefined}
          rows={rows}
          backLabel={backLabel}
          onBack={onBackFromItem}
          onEmployer={onEmployer}
          onOpenAd={onOpenAd}
          onExploreJobs={onExploreJobs}
        />
      </div>
    )
  }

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
                onClick={() => onView(v)}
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
              {query.role.includes(',') && (
                <option value={query.role}>
                  {rolesOf(query.role).map(roleName).join(', ')}
                </option>
              )}
              {ROLE_KEYS.map((k) => (
                <option key={k} value={k}>
                  {roleName(k)}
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
                <option key={c} value={c === ALL_SWEDEN ? '' : c}>
                  {c}
                </option>
              ))}
            </select>
          </RailField>
        </RailSection>
      </EditorialRail>

      {view === 'team' ? (
        <TeamSignals
          since={since}
          onEmployer={onEmployer}
          onOpenAd={onOpenAd}
        />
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
          onOpenItem={onOpenItem}
        />
      ) : (
        <AwardsFeed
          orgs={orgs}
          stack={stackOf(query.stack)}
          query={query}
          counties={counties}
          since={since}
          onOpenItem={onOpenItem}
          onPreviewContract={(pubNum, orgId) =>
            setPreview({ kind: 'contract', pubNum, orgId })
          }
        />
      )}
      {preview?.kind === 'contract' &&
        (() => {
          const primaryOrg = orgs.organisations[preview.orgId]
          const award = primaryOrg?.awards.find(
            (a) => a.publication_number === preview.pubNum,
          )
          if (!award) return null
          const suppliers = Object.entries(orgs.organisations)
            .filter(([, o]) =>
              o.awards.some((a) => a.publication_number === preview.pubNum),
            )
            .map(([id, o]) => ({
              orgId: id,
              name: o.name,
              openAds: o.open.ads + (o.open.career_board ?? 0),
            }))
            .sort(
              (a, b) =>
                b.openAds - a.openAds || a.name.localeCompare(b.name, 'sv'),
            )
          return (
            <ContractPreview
              award={award}
              primaryOrgId={preview.orgId}
              primaryOrg={primaryOrg}
              suppliers={suppliers}
              chosenSet={chosenStack}
              onClose={() => setPreview(null)}
              onOpenDetails={(itemId) => onOpenItem(itemId)}
              onOpenEmployer={(orgId) => {
                if (employerIndex?.employers.some((e) => e.org === orgId)) {
                  setPreview({ kind: 'employer', orgId })
                } else {
                  setPreview(null)
                  onEmployer(orgId)
                }
              }}
            />
          )
        })()}
      {preview?.kind === 'employer' &&
        (() => {
          const item = employerIndex?.employers.find(
            (e) => e.org === preview.orgId,
          )
          if (!item) return null
          const empOpenRows = rows.filter(
            (r) =>
              !r.ad.removed_at && r.ad.organisation_number === preview.orgId,
          )
          return (
            <EmployerPreview
              employer={item}
              openRows={empOpenRows}
              chosenSet={chosenStack}
              onClose={() => setPreview(null)}
              onOpenProfile={(orgId) => onEmployer(orgId)}
              onOpenAd={(adId) => onOpenAd(adId)}
              onFilterEmployerAds={(orgId) => onExploreJobs(orgId)}
            />
          )
        })()}
    </section>
  )
}
