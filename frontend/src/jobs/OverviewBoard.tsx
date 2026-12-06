/**
 * Overview tab (#jobs): full-bleed layered walkthrough over the live interactive job dot map,
 * followed by a keyboard-accessible results list and contract/hiring signals.
 */
import type { Delivered, Mine, Row } from './data'
import type { Employers, Organisations } from './model'
import type { Tab } from './Filters'
import NewMatchesHero from './NewMatchesHero'
import type { UserPreferences } from './preferences'

type Props = {
  data: Delivered
  rows: Row[]
  orgs: Organisations | null
  employers: Employers | null
  day: string
  prefs: UserPreferences
  onPrefs: (next: UserPreferences) => void
  prefsSynced: boolean
  owner: boolean
  onOpenAd: (id: string) => void
  onMark: (id: string, mark: Mine | undefined) => void
  onViewMatches: (extra?: { skill?: string }) => void
  onOpenCluster: (roleKey: string) => void
  onSignIn: () => void
  onOpenEmployer: (orgNumber: string) => void
  onSkill: (skill: string) => void
  onTab: (tab: Tab) => void
}

export default function OverviewBoard({
  data,
  rows,
  orgs,
  employers,
  day: todayDay,
  prefs,
  onPrefs,
  prefsSynced,
  owner,
  onOpenAd,
  onMark,
  onViewMatches,
  onOpenCluster,
  onSignIn,
  onOpenEmployer,
  onTab,
}: Props) {
  return (
    <div className="ja-overview">
      <NewMatchesHero
        data={data}
        rows={rows}
        orgs={orgs}
        employers={employers}
        day={todayDay}
        prefs={prefs}
        onPrefs={onPrefs}
        prefsSynced={prefsSynced}
        owner={owner}
        onOpenAd={onOpenAd}
        onMark={onMark}
        onViewAll={onViewMatches}
        onBrowseAll={() => onTab('')}
        onOpenCluster={onOpenCluster}
        onSignIn={onSignIn}
        onOpenEmployer={onOpenEmployer}
        onOpenUpcoming={() => onTab('upcoming')}
      />
    </div>
  )
}
