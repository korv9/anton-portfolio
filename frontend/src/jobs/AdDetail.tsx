/**
 * One ad on the desk: title, employer and place, what the ad asks for (skills as tags, grouped
 * as the ad grades them), the ad itself, and an aside of quick facts with the reader's marks
 * (save, applied, close) and the way to apply, and below it the employer (Company). Every
 * technology is a button that filters the board on it.
 */
import type { ReactNode } from 'react'
import { l } from '../i18n'
import { loaded, useJson } from '../useJson'
import type { CvMatchResult } from './cvMatch'
import { https, workModeOf, type Mine, type Row, type WorkMode } from './data'
import type { ContractMatchesFile } from './model'
import AdText from './AdText'
import EmployerBrick from './EmployerBrick'
import { day, expLabel, expTone, levelWhy, left } from './labels'
import { daysBetween, EARLY_CAREER_ENABLED } from './query'
import { stackFit } from './stack'
import { useIsMobile } from './BrickSurface'
import { Chevron, ToneMark } from './BrickMarks'
import { canonicalSkill, evaluateTechnicalFit } from './techMatch'

const EC_SIGNAL_TEXT: Record<string, [string, string]> = {
  open_to_new: [
    'Open to graduates or early-career candidates.',
    'Öppen för nyexaminerade eller tidigt i karriären.',
  ],
  no_experience_required: [
    'No prior professional experience required.',
    'Ingen tidigare arbetslivserfarenhet krävs.',
  ],
  potential_over_experience: [
    'Values potential and willingness to learn.',
    'Värdesätter potential och vilja att utvecklas.',
  ],
  gradual_responsibility: [
    'Gradually increasing responsibility.',
    'Successivt ökande ansvar i rollen.',
  ],
  team_support_experienced: [
    'Works alongside experienced colleagues.',
    'Arbete nära erfarna kollegor.',
  ],
  receives_guidance: [
    'Mentorship or guidance is provided.',
    'Handledning eller mentorskap erbjuds.',
  ],
  training_offered: [
    'Structured onboarding or training.',
    'Strukturerad introduktion eller upplärning.',
  ],
  flexible_experience: [
    'Previous experience is preferred or flexible.',
    'Tidigare erfarenhet är meriterande eller flexibel.',
  ],
  education_accessible: [
    'Relevant education or projects are highlighted.',
    'Relevant utbildning eller projekt lyfts fram.',
  ],
  several_levels: [
    'Open to multiple experience levels.',
    'Öppen för flera erfarenhetsnivåer.',
  ],
  years_preferred_low: [
    'Years of experience listed as preferred.',
    'Erfarenhetsår anges som meriterande.',
  ],
  years_required_low: [
    'Low experience requirement (0–1 years).',
    'Lågt erfarenhetskrav (0–1 år).',
  ],
}
import { useAdText } from './useJobData'

type Props = {
  row: Row
  opened: boolean
  /** Sets or clears a mark; a pressed button clears its own. */
  onMark: (id: string, mark: Mine | undefined) => void
  /** Where the marks are kept, said quietly under the buttons. */
  kept: string
  today: string
  /** The reader's stack (stack.ts); the fit and the tags follow it when it is not empty. */
  stack: string[]
  onBack: () => void
  /** Open ads with the most technologies in common (similar.ts), and their addresses. */
  similar: Row[]
  href: (id: string) => string
  /** Opens another ad internally (preserving history depth and return label). */
  onOpenAd?: (id: string) => void
  /** Filters the board on a technology (features.json). */
  onSkill: (name: string) => void
  /** Opens the employer profile for this organisation number. */
  onEmployer: (number: string) => void
  /** Opens an internal contract detail view for a potentially related TED award. */
  onOpenContract?: (publicationNumber: string, orgNumber: string) => void
  /** Skill name -> kind (cloud, platform, language, database, framework, practice). */
  featureKinds?: Map<string, string>
  /** Optional custom label for the back button (e.g., when opened from Map view). */
  backLabel?: string
  /** Optional explainable client-side CV match breakdown. */
  cvMatch?: CvMatchResult | null
}

const FIT_WORD: Record<string, [string, string]> = {
  strong: ['Strong', 'Stark'],
  possible: ['Possible', 'Möjlig'],
  stretch: ['Stretch', 'Utmaning'],
  outside: ['Outside', 'Utanför'],
}
const MARKS: [Mine, [string, string]][] = [
  ['saved', ['Save', 'Spara']],
  ['applied', ['Mark as applied', 'Markera som sökt']],
  ['closed', ['Close', 'Stäng']],
]
const WORK_MODE_LABEL: Record<WorkMode, [string, string]> = {
  remote: ['Remote', 'Distans'],
  hybrid: ['Hybrid', 'Hybrid'],
  onsite: ['On-site', 'På plats'],
}

/** A section that a phone shows folded, so the ad itself comes first. */
function Fold({
  id,
  title,
  folded,
  children,
}: {
  id: string
  title: string
  folded: boolean
  children: ReactNode
}) {
  return folded ? (
    <details className="ja-fold">
      <summary>
        <h3>{title}</h3>
        <Chevron />
      </summary>
      {children}
    </details>
  ) : (
    <section aria-labelledby={id}>
      <h3 id={id}>{title}</h3>
      {children}
    </section>
  )
}

export default function AdDetail({
  row,
  opened,
  onMark,
  kept,
  today,
  stack,
  similar,
  href,
  onOpenAd,
  onBack,
  onSkill,
  onEmployer,
  onOpenContract,
  featureKinds,
  backLabel,
  cvMatch,
}: Props) {
  const { ad, mine } = row
  const isMobile = useIsMobile()
  const orgNum = ad.organisation_number ?? undefined
  const contractMatchesFile = loaded(
    useJson<ContractMatchesFile>('job-assistant/contract-matches.json'),
  )
  const jobMatchKey =
    row.canonical_id ?? ad.id.replace(/^links-(?=(?:ats|jsearch)-)/, '')
  const relatedContracts = contractMatchesFile?.by_job[jobMatchKey] ?? []
  const source = https(ad.source_url)
  const apply = https(ad.application_url) ?? source
  const place = [ad.municipality, ad.region].filter(Boolean).join(', ')
  const exp = expLabel(row.facts)
  const { text: adFullText } = useAdText(
    ad.id,
    !row.external && stack.length > 0,
  )
  const techEval =
    stack.length > 0 ? evaluateTechnicalFit(row, stack, adFullText) : null
  const tone = expTone(row.facts)
  const why = levelWhy(row.facts)
  const days = daysBetween(today, ad.application_deadline)
  const skills = row.features ?? []
  const reqSkills = row.required ?? row.facts?.required ?? []
  const reqSet = new Set(reqSkills)
  const prefSkills = (row.preferred ?? row.facts?.preferred ?? []).filter(
    (s) => !reqSet.has(s),
  )
  const prefSet = new Set(prefSkills)
  const otherSkills = skills.filter((s) => !reqSet.has(s) && !prefSet.has(s))
  const hasStrengths = reqSkills.length > 0 || prefSkills.length > 0
  const workMode =
    row.work_mode ?? workModeOf(row.facts, row.ad.workplace_model)
  const languages = row.languages ?? row.facts?.languages ?? []
  const clearance = Boolean(row.clearance ?? row.facts?.clearance)
  const own = stackFit(row, stack)
  const inStack = new Set(
    stack.map((s) => canonicalSkill(s).toLowerCase()).filter(Boolean),
  )
  const hasInStack = (skill: string) =>
    inStack.has(canonicalSkill(skill).toLowerCase())
  const fitClass = techEval?.fitClass ?? own?.class
  const platforms = skills.filter((s) => {
    const kind = featureKinds?.get(s)
    return kind === 'cloud' || kind === 'platform'
  })
  const renderSkills = (
    list: string[],
    strength: 'required' | 'preferred' | 'ambiguous',
  ) => (
    <ul className="ja-tags" data-strength={strength}>
      {list.map((skill) => (
        <li key={skill} data-have={(own && hasInStack(skill)) || undefined}>
          <button type="button" onClick={() => onSkill(skill)}>
            {skill}
          </button>
        </li>
      ))}
    </ul>
  )

  const asks = skills.length > 0 && (
    <section aria-labelledby="ja-asks">
      <h3 id="ja-asks">
        {l('What the ad asks for', 'Vad annonsen efterfrågar')}
      </h3>
      {hasStrengths ? (
        <div className="ja-skill-groups">
          {reqSkills.length > 0 && (
            <div className="ja-skill-group">
              <p className="ja-label">{l('Required', 'Krav')}</p>
              {renderSkills(reqSkills, 'required')}
            </div>
          )}
          {prefSkills.length > 0 && (
            <div className="ja-skill-group">
              <p className="ja-label">{l('Nice to have', 'Meriterande')}</p>
              {renderSkills(prefSkills, 'preferred')}
            </div>
          )}
          {otherSkills.length > 0 && (
            <div className="ja-skill-group">
              <p className="ja-label">{l('Also mentioned', 'Nämns även')}</p>
              {renderSkills(otherSkills, 'ambiguous')}
            </div>
          )}
        </div>
      ) : (
        <>
          {renderSkills(skills, 'ambiguous')}
          <p className="ja-label">
            {l(
              'The ad does not separate required from nice to have',
              'Annonsen skiljer inte på krav och meriterande',
            )}
          </p>
        </>
      )}
    </section>
  )
  const brick = (
    <EmployerBrick
      orgNumber={orgNum}
      userStack={stack}
      onOpenEmployer={onEmployer}
    />
  )
  const facts = (
    <aside className="ja-facts" aria-label={l('Quick facts', 'Snabbfakta')}>
      <dl>
        <div>
          <dt className="ja-label">{l('Apply by', 'Sök senast')}</dt>
          <dd>
            {day(ad.application_deadline)}
            {days != null && ` · ${left(days)}`}
          </dd>
        </div>
        {(ad.employment_type || ad.working_hours) && (
          <div>
            <dt className="ja-label">{l('Employment', 'Anställning')}</dt>
            <dd lang="sv">
              {[ad.employment_type, ad.working_hours]
                .filter(Boolean)
                .join(', ')}
            </dd>
          </div>
        )}
        <div>
          <dt className="ja-label">{l('Published', 'Publicerad')}</dt>
          <dd>{day(ad.published)}</dd>
        </div>
        {!isMobile && exp && (
          <div>
            <dt className="ja-label">{l('Experience', 'Erfarenhet')}</dt>
            <dd>
              <span className="ja-exp-tag" data-exp={tone}>
                {exp}
              </span>
            </dd>
          </div>
        )}
        {!isMobile && platforms.length > 0 && (
          <div>
            <dt className="ja-label">
              {l('Platform & cloud', 'Plattform & moln')}
            </dt>
            <dd>{platforms.join(' · ')}</dd>
          </div>
        )}
        {!isMobile && skills.length > 0 && (
          <div className="ja-facts-stack">
            <dt className="ja-label">{l('Full stack', 'Fullständig stack')}</dt>
            <dd>
              <ul className="ja-tags ja-facts-tags">
                {skills.map((skill) => (
                  <li
                    key={skill}
                    data-have={(own && hasInStack(skill)) || undefined}
                  >
                    <button type="button" onClick={() => onSkill(skill)}>
                      {skill}
                    </button>
                  </li>
                ))}
              </ul>
            </dd>
          </div>
        )}
        {own && fitClass && (
          <div>
            <dt className="ja-label">{l('Fit', 'Passform')}</dt>
            <dd>
              {l(
                `${FIT_WORD[fitClass][0]}: ${own.have.length} of ${own.have.length + own.missing.length} technologies in your stack`,
                `${FIT_WORD[fitClass][1]}: ${own.have.length} av ${own.have.length + own.missing.length} tekniker i din stack`,
              )}
            </dd>
          </div>
        )}
        {ad.removed_at && (
          <div>
            <dt className="ja-label">{l('Removed', 'Borttagen')}</dt>
            <dd>{day(ad.removed_at)}</dd>
          </div>
        )}
      </dl>
      <div className="ja-actions">
        {MARKS.map(([mark, name]) => (
          <button
            key={mark}
            type="button"
            className="btn-quiet"
            aria-pressed={mine === mark}
            onClick={() => onMark(ad.id, mine === mark ? undefined : mark)}
          >
            {l(...name)}
          </button>
        ))}
        {(!isMobile || mine) && (
          <p className="ja-label ja-kept" key={mine ?? 'none'}>
            {kept}
          </p>
        )}
        {apply && (
          <a
            className="btn ja-apply"
            href={apply}
            target="_blank"
            rel="noreferrer"
          >
            {l('Apply at the employer', 'Sök hos arbetsgivaren')}
            <svg viewBox="0 0 24 24" width="14" height="14" aria-hidden="true">
              <path
                d="M7 17L17 7M9 7h8v8"
                fill="none"
                stroke="currentColor"
                strokeWidth="2"
              />
            </svg>
          </a>
        )}
      </div>
    </aside>
  )

  return (
    <article className="ja-detail" aria-labelledby="ja-detail-title">
      <button type="button" className="btn-text ja-back" onClick={onBack}>
        <svg viewBox="0 0 12 12" width="12" height="12" aria-hidden="true">
          <path
            d="M8 2L4 6l4 4"
            fill="none"
            stroke="currentColor"
            strokeWidth="1.5"
          />
        </svg>
        {backLabel ?? l('Back to the list', 'Tillbaka till listan')}
      </button>
      <div className="ja-detail-head">
        <h2 id="ja-detail-title">{ad.headline}</h2>
        <div className="ja-employer-row">
          <p className="ja-employer">
            <strong>{ad.employer}</strong>
            {place ? ` · ${place}` : isMobile && ` · ${l('Sweden', 'Sverige')}`}
            {' · '}
            <span className="ja-exp-tag" data-exp={tone}>
              {isMobile && <ToneMark tone={tone} />}
              {exp}
            </span>
          </p>
          {why && (
            <details className="ja-why">
              <summary>{l('Why this level?', 'Varför denna nivå?')}</summary>
              <p>{why}</p>
            </details>
          )}
          {EARLY_CAREER_ENABLED && row.facts?.early_career && (
            <details className="ja-why">
              <summary>
                {l('Potentially junior-friendly', 'Potentiellt juniorvänlig')}
              </summary>
              <p>
                {row.facts.early_career.signals
                  .map((s) => (EC_SIGNAL_TEXT[s] ? l(...EC_SIGNAL_TEXT[s]) : s))
                  .join(' ')}
              </p>
              <p>
                <em>&ldquo;{row.facts.early_career.quote}&rdquo;</em>
              </p>
            </details>
          )}
          {ad.organisation_number && (
            <button
              type="button"
              className="ja-view-employer"
              onClick={() => onEmployer(ad.organisation_number!)}
            >
              {l('View employer →', 'Visa arbetsgivare →')}
            </button>
          )}
        </div>
        {(workMode || languages.length > 0 || clearance) && (
          <ul
            className="ja-meta-badges"
            aria-label={l('Work conditions', 'Villkor')}
          >
            {workMode && (
              <li className="ja-badge">{l(...WORK_MODE_LABEL[workMode])}</li>
            )}
            {languages.includes('sv') && (
              <li className="ja-badge">
                {l('Swedish required', 'Svenska krävs')}
              </li>
            )}
            {languages.includes('en') && (
              <li className="ja-badge">
                {l('English required', 'Engelska krävs')}
              </li>
            )}
            {clearance && (
              <li className="ja-badge">
                {l('Security clearance', 'Säkerhetsprövning')}
              </li>
            )}
          </ul>
        )}
      </div>

      {isMobile && facts}
      <div className="ja-detail-main">
        {isMobile && asks}
        {cvMatch && (
          <section
            className="ja-fit-evidence ja-cv-match-card"
            aria-labelledby="ja-cv-match-heading"
          >
            <div className="ja-cv-match-head">
              <h3 id="ja-cv-match-heading">{l('CV match', 'CV-matchning')}</h3>
              <span className="ja-cv-match-pct">{cvMatch.score}%</span>
            </div>
            {cvMatch.reasons.length > 0 && (
              <p className="ja-fit-summary">{cvMatch.reasons.join(' · ')}</p>
            )}
            {(cvMatch.matchedRequired.length > 0 ||
              cvMatch.matchedPreferred.length > 0) && (
              <p className="ja-cv-match-line">
                <strong>{l('Matched from CV', 'Matchar ditt CV')}:</strong>{' '}
                {[...cvMatch.matchedRequired, ...cvMatch.matchedPreferred].join(
                  ', ',
                )}
              </p>
            )}
            {cvMatch.missingRequired.length > 0 && (
              <p className="ja-cv-match-line ja-cv-match-gaps">
                <strong>
                  {l('Missing key requirements', 'Saknade nyckelkrav')}:
                </strong>{' '}
                {cvMatch.missingRequired.join(', ')}
              </p>
            )}
          </section>
        )}

        {techEval && techEval.explanation && (
          <div className="ja-fit-evidence" data-tier={techEval.tier}>
            <Fold
              id="ja-fit-heading"
              title={l(
                'Why this matches your stack',
                'Varför detta matchar din stack',
              )}
              folded={isMobile}
            >
              <p className="ja-fit-summary">{techEval.explanation}</p>
              {techEval.evidence.length > 0 && (
                <ul className="ja-fit-quotes">
                  {techEval.evidence.slice(0, 4).map((q, i) => (
                    <li key={`${q.skill}-${i}`}>
                      <span className="ja-fit-kind" data-kind={q.kind}>
                        {q.skill}
                      </span>{' '}
                      <span>“{q.snippet}”</span>
                    </li>
                  ))}
                </ul>
              )}
            </Fold>
          </div>
        )}

        {row.external ? (
          <section aria-labelledby="ja-external">
            {row.brief && <p className="ja-brief">{row.brief}</p>}
            <h3 id="ja-external">{l('The ad is on', 'Annonsen finns på')}</h3>
            <ul className="ja-similar">
              {row.external.map((x) => {
                const url = https(x.url)
                return (
                  <li key={x.url}>
                    {url ? (
                      <a href={url} target="_blank" rel="noreferrer">
                        {x.site} ↗
                      </a>
                    ) : (
                      <span>{x.site}</span>
                    )}
                  </li>
                )
              })}
            </ul>
          </section>
        ) : (
          <AdText id={ad.id} opened={opened} source={source} />
        )}

        <a
          className="btn-quiet"
          href={
            '#platform?view=inspect&id=' +
            encodeURIComponent(
              row.canonical_id ??
                ad.id.replace(/^links-(?=(?:ats|jsearch)-)/, ''),
            )
          }
        >
          {l('How was this job processed?', 'Hur behandlades annonsen?')}
        </a>
        {row.sources && row.sources.length > 1 && (
          <Fold
            id="ja-sources"
            title={l('Found on multiple sources', 'Hittad på flera källor')}
            folded={isMobile}
          >
            <ul className="ja-similar">
              {row.sources.map((s) => {
                const u = https(s.url)
                return (
                  <li key={`${s.source}-${s.source_id}`}>
                    {u ? (
                      <a href={u} target="_blank" rel="noreferrer">
                        {s.label} ↗
                      </a>
                    ) : (
                      <span>{s.label}</span>
                    )}
                  </li>
                )
              })}
            </ul>
          </Fold>
        )}

        {!isMobile && asks}
        {relatedContracts.length > 0 && (
          <Fold
            id="ja-related-contracts"
            title={l(
              'Potentially related public contracts (inferred)',
              'Potentiellt relaterade offentliga kontrakt (indikator)',
            )}
            folded={isMobile}
          >
            <p className="ja-muted">
              {l(
                'Same verified employer within 90 days of TED publication with matching technology or direct-award evidence. Temporal/skill overlap only — not confirmed contract staffing.',
                'Samma verifierade arbetsgivare inom 90 dagar från TED-publicering med matchande tekniker eller direkt tilldelning. Endast tids-/tekniköverlapp — inte bekräftad bemanning.',
              )}
            </p>
            <ul className="ja-similar">
              {relatedContracts.slice(0, 3).map((c) => (
                <li key={`${c.publication_number}::${c.organisation_number}`}>
                  {onOpenContract ? (
                    <button
                      type="button"
                      className="btn-text"
                      onClick={() =>
                        onOpenContract(
                          c.publication_number,
                          c.organisation_number,
                        )
                      }
                    >
                      {c.title ?? c.publication_number}
                    </button>
                  ) : (
                    <span>{c.title ?? c.publication_number}</span>
                  )}
                  <span className="ja-muted">
                    {' · '}+{c.days_after_award}d
                    {c.buyer ? ` · ${c.buyer}` : ''}
                    {c.matched_skills.length > 0
                      ? ` · ${c.matched_skills.join(', ')}`
                      : ''}
                  </span>
                </li>
              ))}
            </ul>
          </Fold>
        )}

        {similar.length > 0 && (
          <Fold
            id="ja-similar"
            title={l('Similar ads', 'Liknande annonser')}
            folded={isMobile}
          >
            <ul className="ja-similar">
              {similar.map((r) => (
                <li key={r.ad.id}>
                  <a
                    href={href(r.ad.id)}
                    onClick={(e) => {
                      if (
                        onOpenAd &&
                        !e.metaKey &&
                        !e.ctrlKey &&
                        !e.shiftKey &&
                        !e.altKey &&
                        e.button === 0
                      ) {
                        e.preventDefault()
                        onOpenAd(r.ad.id)
                      }
                    }}
                  >
                    {r.ad.headline}
                  </a>
                  <span className="ja-muted"> · {r.ad.employer}</span>
                </li>
              ))}
            </ul>
          </Fold>
        )}
      </div>

      <div className="ja-detail-rail">
        <div className="ja-detail-employer-slot">
          {isMobile && orgNum ? (
            <Fold
              id="ja-about-employer"
              title={l('About the employer', 'Om arbetsgivaren')}
              folded
            >
              {brick}
            </Fold>
          ) : (
            brick
          )}
        </div>
        {!isMobile && facts}
      </div>
    </article>
  )
}
