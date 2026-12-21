/**
 * One ad on the desk: title, employer and place, what the ad asks for (skills as tags, grouped
 * as the ad grades them), the ad itself, and an aside of quick facts with the reader's marks
 * (save, applied, close) and the way to apply, and below it the employer (Company). Every
 * technology is a button that filters the board on it.
 */
import { l } from '../i18n'
import { loaded, useJson } from '../useJson'
import BrickCard from './BrickCard'
import type { CvMatchResult } from './cvMatch'
import { https, workModeOf, type Mine, type Row, type WorkMode } from './data'
import AdText from './AdText'
import { day, expLabel, expTone, left } from './labels'
import type { Employers, Organisations } from './model'
import { daysBetween } from './query'
import { stackFit } from './stack'
import { canonicalSkill, evaluateTechnicalFit } from './techMatch'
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
  /** Filters the board on a technology (features.json). */
  onSkill: (name: string) => void
  /** Searches the board for the employer's name. */
  /** Filters the board on the employer's organisation number. */
  onEmployer: (number: string) => void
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

export default function AdDetail({
  row,
  opened,
  onMark,
  kept,
  today,
  stack,
  similar,
  href,
  onBack,
  onSkill,
  onEmployer,
  featureKinds,
  backLabel,
  cvMatch,
}: Props) {
  const { ad, mine } = row
  const orgsFile = loaded(
    useJson<Organisations>('job-assistant/organisations.json'),
  )
  const employersFile = loaded(
    useJson<Employers>('job-assistant/employers.json'),
  )
  const orgNum = ad.organisation_number ?? undefined
  const orgInfo = orgNum ? orgsFile?.organisations[orgNum] : undefined
  const empInfo = orgNum ? employersFile?.employers[orgNum] : undefined
  const latestFin = empInfo?.years
    ?.slice()
    .reverse()
    .find((y) => y.revenue != null || y.employees != null || y.profit != null)
  const recentAwards = (orgInfo?.awards ?? []).slice(0, 3)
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
      <div className="ja-detail-main">
        <h2 id="ja-detail-title">{ad.headline}</h2>
        <div className="ja-employer-row">
          <p className="ja-employer">
            <strong>{ad.employer}</strong>
            {place && ` · ${place}`}
            {' · '}
            <span className="ja-exp-tag" data-exp={tone}>
              {exp}
            </span>
          </p>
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
          <section
            className="ja-fit-evidence"
            aria-labelledby="ja-fit-heading"
            data-tier={techEval.tier}
          >
            <h3 id="ja-fit-heading">
              {l(
                'Why this matches your stack',
                'Varför detta matchar din stack',
              )}
            </h3>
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
          </section>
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
          <section aria-labelledby="ja-sources">
            <h3 id="ja-sources">
              {l('Found on multiple sources', 'Hittad på flera källor')}
            </h3>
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
          </section>
        )}

        {skills.length > 0 && (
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
        )}
        {similar.length > 0 && (
          <section aria-labelledby="ja-similar">
            <h3 id="ja-similar">{l('Similar ads', 'Liknande annonser')}</h3>
            <ul className="ja-similar">
              {similar.map((r) => (
                <li key={r.ad.id}>
                  <a href={href(r.ad.id)}>{r.ad.headline}</a>
                  <span className="ja-muted"> · {r.ad.employer}</span>
                </li>
              ))}
            </ul>
          </section>
        )}
        {orgNum && (orgInfo || empInfo) && (
          <section
            className="ja-ad-employer-bricks"
            aria-label={l('Employer & contracts', 'Arbetsgivare & kontrakt')}
          >
            <div className="ja-card-head">
              <h3 className="ja-label">
                {l(
                  'Employer & public contracts',
                  'Arbetsgivare & offentliga kontrakt',
                )}
              </h3>
              <button
                type="button"
                className="btn-text"
                onClick={() => onEmployer(orgNum)}
              >
                {l('Full dossier →', 'Full bolagsbild →')}
              </button>
            </div>
            {orgInfo?.insolvency_warning && (
              <p className="ja-stale" role="status">
                {l(
                  'Bolagsverket reports deregistration or ongoing insolvency/restructuring.',
                  'Bolagsverket anger avregistrering eller pågående avveckling/omstrukturering.',
                )}
              </p>
            )}
            <div className="ja-ad-health-strip">
              <div
                className="ja-ad-health-brick"
                data-brick={
                  orgInfo?.intermediary || empInfo?.intermediary
                    ? 'mid'
                    : 'junior'
                }
              >
                <span className="ja-label">{l('Type', 'Typ')}</span>
                <strong>
                  {orgInfo?.intermediary || empInfo?.intermediary
                    ? l('Consultancy / staffing', 'Konsult / bemanning')
                    : orgInfo?.sector === 'public'
                      ? l('Public sector', 'Offentlig sektor')
                      : l('Direct employer', 'Direkt arbetsgivare')}
                </strong>
              </div>
              {latestFin?.employees != null && (
                <div className="ja-ad-health-brick" data-brick="none">
                  <span className="ja-label">
                    {l('Employees', 'Anställda')} (
                    {latestFin.year_end.slice(0, 4)})
                  </span>
                  <strong>
                    {Math.round(latestFin.employees).toLocaleString('sv-SE')}
                  </strong>
                </div>
              )}
              {latestFin?.revenue != null && (
                <div className="ja-ad-health-brick" data-brick="mid">
                  <span className="ja-label">{l('Revenue', 'Omsättning')}</span>
                  <strong>
                    {(latestFin.revenue / 1e6).toLocaleString('sv-SE', {
                      maximumFractionDigits: 1,
                    })}{' '}
                    {l('MSEK', 'mkr')}
                  </strong>
                </div>
              )}
              {latestFin?.profit != null && (
                <div
                  className="ja-ad-health-brick"
                  data-brick={latestFin.profit < 0 ? 'senior' : 'junior'}
                >
                  <span className="ja-label">{l('Profit', 'Resultat')}</span>
                  <strong>
                    {(latestFin.profit / 1e6).toLocaleString('sv-SE', {
                      maximumFractionDigits: 1,
                    })}{' '}
                    {l('MSEK', 'mkr')}
                  </strong>
                </div>
              )}
            </div>
            {recentAwards.length > 0 && (
              <ul className="jb-brick-wall">
                {recentAwards.map((a) => {
                  const tedUrl = https(
                    a.url ??
                      `https://ted.europa.eu/en/notice/-/detail/${encodeURIComponent(a.publication_number)}`,
                  )
                  const valueM =
                    a.value != null && a.value >= 1_000_000
                      ? `${Math.round(a.value / 1_000_000)}`
                      : null
                  const single =
                    a.intensity === 'high' ||
                    (a.kind !== 'framework' && a.winners === 1)
                  return (
                    <li key={a.publication_number}>
                      <BrickCard
                        tone={single ? 'junior' : 'mid'}
                        title={
                          a.title ??
                          l('Public IT contract', 'Offentligt IT-kontrakt')
                        }
                        subtitle={`${a.buyer ?? '–'} · ${a.published}`}
                        tags={(a.skills ?? []).slice(0, 3).map((s) => s.skill)}
                        metric={valueM ?? (single ? '1w' : 'TED')}
                        metricUnit={
                          valueM
                            ? a.currency === 'EUR'
                              ? 'M€'
                              : a.currency === 'USD'
                                ? 'M$'
                                : a.currency && a.currency !== 'SEK'
                                  ? `M ${a.currency}`
                                  : 'M kr'
                            : undefined
                        }
                        href={tedUrl ?? undefined}
                        external={Boolean(tedUrl)}
                      />
                    </li>
                  )
                })}
              </ul>
            )}
          </section>
        )}
      </div>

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
          {exp && (
            <div>
              <dt className="ja-label">{l('Experience', 'Erfarenhet')}</dt>
              <dd>
                <span className="ja-exp-tag" data-exp={tone}>
                  {exp}
                </span>
              </dd>
            </div>
          )}
          {platforms.length > 0 && (
            <div>
              <dt className="ja-label">
                {l('Platform & cloud', 'Plattform & moln')}
              </dt>
              <dd>{platforms.join(' · ')}</dd>
            </div>
          )}
          {skills.length > 0 && (
            <div className="ja-facts-stack">
              <dt className="ja-label">
                {l('Full stack', 'Fullständig stack')}
              </dt>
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
          <p className="ja-label ja-kept" key={mine ?? 'none'}>
            {kept}
          </p>
          {apply && (
            <a
              className="btn ja-apply"
              href={apply}
              target="_blank"
              rel="noreferrer"
            >
              {l('Apply at the employer', 'Sök hos arbetsgivaren')}
              <svg
                viewBox="0 0 24 24"
                width="14"
                height="14"
                aria-hidden="true"
              >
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
    </article>
  )
}
