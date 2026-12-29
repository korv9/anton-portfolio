/**
 * Advertisement detail view prioritising the actual job advertisement:
 *   1. Job title
 *   2. Employer name (clickable)
 *   3. Location, experience and work arrangement in one compact line
 *   4. Application deadline
 *   5. Actual original advertisement description (or excerpt + direct link)
 *   6. Application link and compact actions (Apply, Save, Mark as applied, Close)
 *   7. Optional secondary information (technologies, stack/CV match, metadata,
 *      employer info, similar ads) collapsed below the advertisement.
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
import { Chevron } from './BrickMarks'
import { canonicalSkill, evaluateTechnicalFit } from './techMatch'
import { useAdText } from './useJobData'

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

type Props = {
  row: Row
  opened: boolean
  onMark: (id: string, mark: Mine | undefined) => void
  kept: string
  today: string
  stack: string[]
  onBack: () => void
  similar: Row[]
  href: (id: string) => string
  onOpenAd?: (id: string) => void
  onSkill: (name: string) => void
  onEmployer: (number: string) => void
  onOpenContract?: (publicationNumber: string, orgNumber: string) => void
  featureKinds?: Map<string, string>
  backLabel?: string
  cvMatch?: CvMatchResult | null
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

function Fold({ title, children }: { title: string; children: ReactNode }) {
  return (
    <details className="ja-fold">
      <summary>
        <span>{title}</span>
        <Chevron />
      </summary>
      <div className="ja-fold-body">{children}</div>
    </details>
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
  backLabel,
  cvMatch,
}: Props) {
  const { ad, mine } = row
  const orgNum = ad.organisation_number ?? undefined
  const contractMatchesFile = loaded(
    useJson<ContractMatchesFile>('job-assistant/contract-matches.json'),
  )
  const jobMatchKey =
    row.canonical_id ?? ad.id.replace(/^links-(?=(?:ats|jsearch)-)/, '')
  const relatedContracts = contractMatchesFile?.by_job[jobMatchKey] ?? []
  const source = https(ad.source_url)
  const apply = https(ad.application_url) ?? source
  const place = ad.municipality ?? ad.region ?? ''
  const exp = expLabel(row.facts)
  const tone = expTone(row.facts)
  const why = levelWhy(row.facts)
  const days = daysBetween(today, ad.application_deadline)
  const workMode =
    row.work_mode ?? workModeOf(row.facts, row.ad.workplace_model)
  const languages = row.languages ?? row.facts?.languages ?? []
  const clearance = Boolean(row.clearance ?? row.facts?.clearance)

  const { text: adFullText } = useAdText(
    ad.id,
    !row.external && stack.length > 0,
  )
  const techEval =
    stack.length > 0 ? evaluateTechnicalFit(row, stack, adFullText) : null
  const own = stackFit(row, stack)
  const inStack = new Set(
    stack.map((s) => canonicalSkill(s).toLowerCase()).filter(Boolean),
  )
  const hasInStack = (skill: string) =>
    inStack.has(canonicalSkill(skill).toLowerCase())

  const skills = row.features ?? []
  const reqSkills = row.required ?? row.facts?.required ?? []
  const reqSet = new Set(reqSkills)
  const prefSkills = (row.preferred ?? row.facts?.preferred ?? []).filter(
    (s) => !reqSet.has(s),
  )
  const prefSet = new Set(prefSkills)
  const otherSkills = skills.filter((s) => !reqSet.has(s) && !prefSet.has(s))
  const hasStrengths = reqSkills.length > 0 || prefSkills.length > 0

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

  const metaParts: ReactNode[] = []
  if (place) metaParts.push(<span key="place">{place}</span>)
  if (exp) {
    metaParts.push(
      <span key="exp" className="ja-exp-inline" data-exp={tone}>
        {exp}
      </span>,
    )
  }
  if (workMode) {
    metaParts.push(<span key="work">{l(...WORK_MODE_LABEL[workMode])}</span>)
  }

  const deadlineText = ad.application_deadline
    ? `${l('Apply by', 'Sök senast')} ${day(ad.application_deadline)}${days != null ? ` (${left(days)})` : ''}`
    : null

  const hasEmploymentMeta = Boolean(
    ad.employment_type ||
    ad.working_hours ||
    ad.published ||
    ad.removed_at ||
    languages.length > 0 ||
    clearance ||
    why ||
    (EARLY_CAREER_ENABLED && row.facts?.early_career),
  )

  const inspectHref =
    '#platform?view=inspect&id=' + encodeURIComponent(jobMatchKey)

  return (
    <article
      className="ja-detail ja-detail-clean"
      aria-labelledby="ja-detail-title"
    >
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

      <header className="ja-detail-head ja-ad-head">
        <h2 id="ja-detail-title">{ad.headline}</h2>
        <p className="ja-ad-employer-line">
          {orgNum ? (
            <button
              type="button"
              className="ja-ad-employer-btn"
              onClick={() => onEmployer(orgNum)}
            >
              {ad.employer}
            </button>
          ) : (
            <span className="ja-ad-employer-name">{ad.employer}</span>
          )}
        </p>
        {metaParts.length > 0 && (
          <p className="ja-ad-meta-line">
            {metaParts.map((part, idx) => (
              <span key={idx} className="ja-ad-meta-seg">
                {idx > 0 && (
                  <span className="ja-ad-sep" aria-hidden="true">
                    ·
                  </span>
                )}
                {part}
              </span>
            ))}
          </p>
        )}
        {deadlineText && <p className="ja-ad-deadline">{deadlineText}</p>}
      </header>

      <div className="ja-detail-main">
        {row.external ? (
          <section
            className="ja-ad-body"
            aria-label={l('Job advertisement', 'Jobbannons')}
          >
            {row.brief && <p className="ja-lead">{row.brief}</p>}
            <ul className="ja-external-links">
              {row.external.map((x) => {
                const url = https(x.url)
                return (
                  <li key={x.url}>
                    {url ? (
                      <a
                        className="btn-text"
                        href={url}
                        target="_blank"
                        rel="noreferrer"
                      >
                        {l(
                          `Read original advertisement on ${x.site}`,
                          `Läs originalannonsen på ${x.site}`,
                        )}{' '}
                        ↗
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

        <div className="ja-ad-action-bar">
          {apply && (
            <a
              className="btn ja-ad-apply-btn"
              href={apply}
              target="_blank"
              rel="noreferrer"
            >
              {l('Apply at the employer', 'Sök hos arbetsgivaren')} ↗
            </a>
          )}
          <div className="ja-ad-mark-group">
            {MARKS.map(([mark, name]) => (
              <button
                key={mark}
                type="button"
                className="btn-quiet ja-ad-mark-btn"
                aria-pressed={mine === mark}
                onClick={() => onMark(ad.id, mine === mark ? undefined : mark)}
              >
                {l(...name)}
              </button>
            ))}
          </div>
          {mine && (
            <p className="ja-label ja-kept" key={mine}>
              {kept}
            </p>
          )}
        </div>

        <div className="ja-ad-secondary">
          {skills.length > 0 && (
            <Fold
              title={l(
                `Extracted technologies (${skills.length})`,
                `Extraherade tekniker (${skills.length})`,
              )}
            >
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
                      <p className="ja-label">
                        {l('Nice to have', 'Meriterande')}
                      </p>
                      {renderSkills(prefSkills, 'preferred')}
                    </div>
                  )}
                  {otherSkills.length > 0 && (
                    <div className="ja-skill-group">
                      <p className="ja-label">
                        {l('Also mentioned', 'Nämns även')}
                      </p>
                      {renderSkills(otherSkills, 'ambiguous')}
                    </div>
                  )}
                </div>
              ) : (
                renderSkills(skills, 'ambiguous')
              )}
            </Fold>
          )}

          {(cvMatch || (techEval && techEval.explanation)) && (
            <Fold
              title={l(
                'Why this matches your stack',
                'Varför detta matchar din stack',
              )}
            >
              {cvMatch && (
                <div className="ja-cv-match-inline">
                  {cvMatch.reasons.length > 0 && (
                    <p className="ja-fit-summary">
                      {cvMatch.reasons.join(' · ')}
                    </p>
                  )}
                  {(cvMatch.matchedRequired.length > 0 ||
                    cvMatch.matchedPreferred.length > 0) && (
                    <p className="ja-cv-match-line">
                      <strong>
                        {l('Matched from CV', 'Matchar ditt CV')}:
                      </strong>{' '}
                      {[
                        ...cvMatch.matchedRequired,
                        ...cvMatch.matchedPreferred,
                      ].join(', ')}
                    </p>
                  )}
                  {cvMatch.missingRequired.length > 0 && (
                    <p className="ja-cv-match-line ja-cv-match-gaps">
                      <strong>
                        {l('Missing requirements', 'Saknade krav')}:
                      </strong>{' '}
                      {cvMatch.missingRequired.join(', ')}
                    </p>
                  )}
                </div>
              )}
              {techEval && techEval.explanation && (
                <>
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
                </>
              )}
            </Fold>
          )}

          {hasEmploymentMeta && (
            <Fold
              title={l(
                'Employment details & metadata',
                'Anställningsdetaljer & metadata',
              )}
            >
              <dl className="ja-meta-dl">
                {(ad.employment_type || ad.working_hours) && (
                  <div>
                    <dt className="ja-label">
                      {l('Employment', 'Anställning')}
                    </dt>
                    <dd lang="sv">
                      {[ad.employment_type, ad.working_hours]
                        .filter(Boolean)
                        .join(', ')}
                    </dd>
                  </div>
                )}
                {ad.published && (
                  <div>
                    <dt className="ja-label">{l('Published', 'Publicerad')}</dt>
                    <dd>{day(ad.published)}</dd>
                  </div>
                )}
                {ad.removed_at && (
                  <div>
                    <dt className="ja-label">{l('Removed', 'Borttagen')}</dt>
                    <dd>{day(ad.removed_at)}</dd>
                  </div>
                )}
                {languages.length > 0 && (
                  <div>
                    <dt className="ja-label">{l('Languages', 'Språk')}</dt>
                    <dd>
                      {[
                        languages.includes('sv') &&
                          l('Swedish required', 'Svenska krävs'),
                        languages.includes('en') &&
                          l('English required', 'Engelska krävs'),
                      ]
                        .filter(Boolean)
                        .join(' · ')}
                    </dd>
                  </div>
                )}
                {clearance && (
                  <div>
                    <dt className="ja-label">{l('Clearance', 'Säkerhet')}</dt>
                    <dd>{l('Security clearance', 'Säkerhetsprövning')}</dd>
                  </div>
                )}
                {why && (
                  <div>
                    <dt className="ja-label">
                      {l('Experience level basis', 'Grund för erfarenhetsnivå')}
                    </dt>
                    <dd>{why}</dd>
                  </div>
                )}
                {EARLY_CAREER_ENABLED && row.facts?.early_career && (
                  <div>
                    <dt className="ja-label">
                      {l(
                        'Potentially junior-friendly',
                        'Potentiellt juniorvänlig',
                      )}
                    </dt>
                    <dd>
                      {row.facts.early_career.signals
                        .map((s) =>
                          EC_SIGNAL_TEXT[s] ? l(...EC_SIGNAL_TEXT[s]) : s,
                        )
                        .join(' ')}{' '}
                      <em>&ldquo;{row.facts.early_career.quote}&rdquo;</em>
                    </dd>
                  </div>
                )}
              </dl>
              {row.sources && row.sources.length > 1 && (
                <div className="ja-meta-sub">
                  <p className="ja-label">
                    {l('Found on multiple sources', 'Hittad på flera källor')}
                  </p>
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
                </div>
              )}
              <p className="ja-meta-inspect">
                <a className="btn-text" href={inspectHref}>
                  {l(
                    'How was this job processed?',
                    'Hur behandlades annonsen?',
                  )}
                </a>
              </p>
            </Fold>
          )}

          {orgNum && (
            <Fold title={l('About the employer', 'Om arbetsgivaren')}>
              <EmployerBrick
                orgNumber={orgNum}
                userStack={stack}
                onOpenEmployer={onEmployer}
              />
            </Fold>
          )}

          {relatedContracts.length > 0 && (
            <Fold
              title={l(
                'Related public contracts',
                'Relaterade offentliga kontrakt',
              )}
            >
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
                    </span>
                  </li>
                ))}
              </ul>
            </Fold>
          )}

          {similar.length > 0 && (
            <Fold title={l('Similar ads', 'Liknande annonser')}>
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
      </div>
    </article>
  )
}
