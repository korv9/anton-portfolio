/**
 * Overview tab (#jobs): static full-viewport map backdrop + 7-step editorial scroll walkthrough.
 */
import type { Delivered, Mine, Row } from './data'
import type { Tab } from './Filters'
import type { Employers, Organisations } from './model'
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
  rows,
  orgs,
  employers,
  prefs,
  onPrefs,
  onOpenAd,
  onViewMatches,
  onOpenEmployer,
  onTab,
}: Props) {
  return (
    <div className="ja-overview">
      <NewMatchesHero
        rows={rows}
        orgs={orgs}
        employers={employers}
        prefs={prefs}
        onPrefs={onPrefs}
        onOpenAd={onOpenAd}
        onViewMatches={onViewMatches}
        onOpenEmployer={onOpenEmployer}
        onTab={onTab}
      />
    </div>
  )
}
