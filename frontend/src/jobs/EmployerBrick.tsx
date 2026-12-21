/**
 * Contextual Employer Brick rendered alongside an opened advertisement (sticky right rail on
 * desktop >= 960px, directly below the ad header on mobile <= 959px).
 *
 * Uses strict exact Swedish `organisation_number` lookup on the cached `employers/index.json`
 * (zero fuzzy matching, zero shard wait, race-safe on rapid ad switching).
 * Rendered as a single semantic <button> with zero nested interactive controls.
 */
import { l } from '../i18n'
import { computeEmployerStackMatch, formatPctSigned } from './employerMatch'
import { useEmployerSummary } from './useEmployerIndex'

type Props = {
  orgNumber?: string | null
  userStack: string[]
  onOpenEmployer: (orgNumber: string) => void
}

export default function EmployerBrick({
  orgNumber,
  userStack,
  onOpenEmployer,
}: Props) {
  const { item } = useEmployerSummary(orgNumber)
  if (!item || !orgNumber) return null

  const match =
    userStack.length > 0
      ? computeEmployerStackMatch(userStack, item.top_skills ?? [])
      : null

  const metaParts: string[] = []
  if (item.industry && item.industry !== 'Unknown')
    metaParts.push(item.industry)
  else if (item.business_model === 'consulting')
    metaParts.push(l('Consulting', 'Konsult'))
  else if (item.business_model === 'staffing_recruitment')
    metaParts.push(l('Staffing', 'Bemanning'))
  else if (item.business_model === 'public_sector')
    metaParts.push(l('Public sector', 'Offentlig sektor'))
  if (item.city) metaParts.push(item.city)

  const junior12m = item.junior_12m ?? 0
  const juniorTotal = item.junior_total ?? 0
  const juniorOpen = item.junior_open ?? 0
  const ted12m = item.ted_12m ?? 0
  const hasJuniorHistory = junior12m > 0 || juniorTotal > 0
  const signalText =
    ted12m > 0
      ? l(
          `${ted12m} public contract${ted12m > 1 ? 's' : ''} (12m)`,
          `${ted12m} ${ted12m > 1 ? 'offentliga kontrakt' : 'offentligt kontrakt'} (12 mån)`,
        )
      : item.emp_yoy_pct != null && item.emp_yoy_pct >= 5
        ? l(
            `Workforce ${formatPctSigned(item.emp_yoy_pct)} YoY`,
            `Anställda ${formatPctSigned(item.emp_yoy_pct)} YoY`,
          )
        : null

  const topSkills = (item.top_skills ?? []).slice(0, 4)
  const matchedSet = new Set(
    (match?.matchedSkills ?? []).map((s: string) => s.toLowerCase()),
  )

  return (
    <button
      type="button"
      className="ja-employer-brick"
      data-employer-org={item.org}
      onClick={() => onOpenEmployer(item.org)}
      aria-label={l(
        `View employer profile for ${item.name}`,
        `Visa arbetsgivarprofil för ${item.name}`,
      )}
    >
      <span className="ja-eb-kicker">{l('Employer', 'Arbetsgivare')}</span>
      <strong className="ja-eb-name">{item.name}</strong>
      {metaParts.length > 0 && (
        <span className="ja-eb-meta">{metaParts.join(' · ')}</span>
      )}

      <span className="ja-eb-metrics">
        <span>
          <strong>{item.open}</strong> {l('open roles', 'öppna roller')}
        </span>
        {match && match.overlapCount > 0 && (
          <span>
            <strong>{match.overlapCount}</strong>{' '}
            {l('stack matches', 'stackträffar')}
          </span>
        )}
      </span>

      {hasJuniorHistory && (
        <span className="ja-eb-note">
          {juniorOpen > 0
            ? l(
                `${juniorOpen} open junior role${juniorOpen > 1 ? 's' : ''}`,
                `${juniorOpen} ${juniorOpen > 1 ? 'öppna juniorroller' : 'öppen juniorroll'}`,
              )
            : l(
                'Previously advertised junior roles',
                'Har annonserat juniorroller tidigare',
              )}
        </span>
      )}

      {signalText && <span className="ja-eb-signal">{signalText}</span>}

      {topSkills.length > 0 && (
        <span className="ja-eb-skills">
          {topSkills.map((s) => (
            <span
              key={s}
              className={
                matchedSet.has(s.toLowerCase())
                  ? 'ja-eb-skill is-hit'
                  : 'ja-eb-skill'
              }
            >
              {s}
            </span>
          ))}
        </span>
      )}

      <span className="ja-eb-cta">
        {l('View employer →', 'Visa arbetsgivare →')}
      </span>
    </button>
  )
}
