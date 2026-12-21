/**
 * Dedicated tabbed Company Dossier for the Employers view: Overview, Open ads, Contracts, and
 * Financials. Clean typographic tabs, plain-English hiring outlook, and scannable facts.
 */
import { useMemo, useState } from 'react'
import { l } from '../i18n'
import { loaded, useJson } from '../useJson'
import BrickCard from './BrickCard'
import CompanyYears, { HiringYears, IndustryVarsel } from './CompanyYears'
import {
  buildEmployerTimelines,
  evidenceLevelLabel,
  intervalLabel,
} from './contractLinks'
import { https, type Row } from './data'
import {
  computeEmployerStackMatch,
  formatPctSigned,
  formatSekCompact,
  type EmployerShardFile,
} from './employerMatch'
import { day, expLabel, expTone, prettyRole } from './labels'
import {
  type Employer,
  type Employers,
  type Organisation,
  type Organisations,
  type Signals,
} from './model'
import { Awards } from './OrgSources'
import { analyzeTechTeam } from './techTeamSignal'

const SECTORS: Record<string, [string, string]> = {
  public: ['Public sector', 'Offentlig sektor'],
  company: ['Limited company', 'Aktiebolag'],
  cooperative: ['Cooperative', 'Ekonomisk förening'],
  nonprofit: ['Non-profit or foundation', 'Ideell förening eller stiftelse'],
  partnership: ['Partnership', 'Handelsbolag eller enkelt bolag'],
  foreign: ['Foreign company', 'Utländskt företag'],
  other: ['Other legal form', 'Annan juridisk form'],
}

export type DossierTab = 'overview' | 'ads' | 'contracts' | 'financials'

type Props = {
  orgNumber: string
  section?: DossierTab
  onSectionChange?: (tab: DossierTab) => void
  shardPath?: string
  userStack?: string[]
  org?: Organisation
  emp?: Employer
  employersFile?: Employers
  orgsFile?: Organisations
  signal?: Signals['employers'][string]
  openAds: Row[]
  allRows?: Row[]
  onOpenAd: (id: string) => void
  onOpenContract?: (publicationNumber: string, orgNumber: string) => void
  onSelectOrg?: (orgNumber: string) => void
  onSkill: (name: string) => void
  onFilterEmployerAds?: (orgNumber: string) => void
  onBack?: () => void
  backLabel?: string
}

const compactExpBadge = (facts: Row['facts']) => {
  const raw = expLabel(facts)
  const cleaned = raw.replace(/\s*(?:yrs?|år)\b/i, '').trim()
  if (/\d/.test(cleaned)) return { num: cleaned, unit: 'y' as const }
  if (/new grad|nyex/i.test(raw))
    return { num: l('Grad', 'Nyex'), unit: undefined }
  if (/junior/i.test(raw)) return { num: 'Jr', unit: undefined }
  if (/senior/i.test(raw)) return { num: 'Sr', unit: undefined }
  return { num: '—', unit: undefined }
}

const adSubtitle = (r: Row) => {
  const parts = [r.ad.municipality ?? l('Sweden', 'Sverige')]
  if (r.ad.application_deadline) parts.push(day(r.ad.application_deadline))
  return parts.join(' · ')
}

const positionTag = (role: string | null | undefined) => {
  if (!role || role === 'other') return l('Career board', 'Karriärsida')
  return prettyRole(role)
}

export default function EmployerDossier({
  orgNumber,
  section,
  onSectionChange,
  shardPath,
  userStack = [],
  org,
  emp,
  employersFile,
  orgsFile,
  signal,
  openAds,
  allRows = [],
  onOpenAd,
  onOpenContract,
  onSelectOrg,
  onSkill,
  onFilterEmployerAds,
  onBack,
  backLabel,
}: Props) {
  const [localSub, setLocalSub] = useState<DossierTab>(section ?? 'overview')
  const requestedSub: DossierTab = section ?? localSub
  const setSub = (next: DossierTab) => {
    setLocalSub(next)
    onSectionChange?.(next)
  }
  const [adFilter, setAdFilter] = useState('')
  const [copied, setCopied] = useState(false)
  const shardFile = loaded(
    useJson<EmployerShardFile>(shardPath ? `job-assistant/${shardPath}` : ''),
  )
  const detail = shardFile?.employers[orgNumber]
  const timelines = useMemo(
    () => (org ? buildEmployerTimelines(orgNumber, org, openAds) : []),
    [orgNumber, org, openAds],
  )
  const name = detail?.name ?? org?.name ?? emp?.name ?? orgNumber
  const sector = detail?.sector ?? org?.sector ?? emp?.sector ?? 'other'
  const isConsultancy =
    detail?.business_model === 'consulting' ||
    detail?.business_model === 'staffing_recruitment' ||
    Boolean(org?.intermediary ?? emp?.intermediary)
  const awards = org?.awards ?? []
  const rawPositions = org?.positions ?? []
  const positions = useMemo(() => {
    const adTitles = new Set(
      openAds.map((r) => r.ad.headline.trim().toLowerCase()),
    )
    return rawPositions.filter(
      (p) => !adTitles.has(p.title.trim().toLowerCase()),
    )
  }, [rawPositions, openAds])
  const pbOpen =
    openAds.length > 0
      ? openAds.filter((r) => r.source_kind === 'platsbanken').length
      : (detail?.hiring.open_platsbanken ?? org?.open?.ads ?? emp?.open ?? 0)
  const elsewhereOpen =
    openAds.length > 0
      ? openAds.filter((r) => r.source_kind !== 'platsbanken').length
      : (detail?.hiring.open_elsewhere ?? org?.open?.elsewhere ?? 0)
  const hasFinancials = Boolean(
    (detail?.financials.years && detail.financials.years.length > 0) ||
    (emp?.years && emp.years.length > 0) ||
    (emp?.section && employersFile?.varsel?.sections[emp.section.code]) ||
    sector === 'public',
  )
  const sub: DossierTab =
    requestedSub === 'financials' && !hasFinancials ? 'overview' : requestedSub
  const employerSkillNames = useMemo(() => {
    if (detail && detail.skills.length > 0)
      return detail.skills.map((s) => s.skill)
    if (org?.skills?.asked && org.skills.asked.length > 0)
      return org.skills.asked.map(([s]) => s)
    if (emp?.features && emp.features.length > 0)
      return emp.features.map(([s]) => s)
    return []
  }, [detail, org, emp])
  const stackMatch = useMemo(
    () =>
      computeEmployerStackMatch(employerSkillNames, userStack, {
        openCount: openAds.length + positions.length,
        ads12m: detail?.hiring.ads_12m ?? emp?.ads ?? 0,
        junior12m: detail?.junior.junior_ads_12m ?? 0,
      }),
    [
      employerSkillNames,
      userStack,
      openAds.length,
      positions.length,
      detail,
      emp,
    ],
  )
  const copyProfileLink = () => {
    const url = `${window.location.origin}${window.location.pathname}#jobbricks?tab=employers&org=${orgNumber}`
    navigator.clipboard?.writeText(url).then(
      () => {
        setCopied(true)
        window.setTimeout(() => setCopied(false), 2000)
      },
      () => {},
    )
  }
  const topMonth = emp ? Math.max(...emp.months, 1) : 1
  const lastMonth = employersFile?.months.at(-1)

  const techTeam = useMemo(
    () =>
      analyzeTechTeam({
        orgNumber,
        name,
        sector,
        isConsultancy,
        emp,
        org,
        orgsFile,
        allRows,
        openAdsCount: openAds.length,
      }),
    [
      orgNumber,
      name,
      sector,
      isConsultancy,
      emp,
      org,
      orgsFile,
      allRows,
      openAds.length,
    ],
  )

  const openSummary = [
    pbOpen > 0
      ? l(`${pbOpen} on Platsbanken`, `${pbOpen} på Platsbanken`)
      : null,
    positions.length > 0
      ? l(
          `${positions.length} on career page`,
          `${positions.length} på karriärsida`,
        )
      : null,
    elsewhereOpen > 0
      ? l(
          `${elsewhereOpen} on other boards`,
          `${elsewhereOpen} på andra sajter`,
        )
      : null,
  ]
    .filter(Boolean)
    .join(' · ')

  return (
    <article className="ja-dossier" aria-labelledby="ja-dossier-title">
      <div className="ja-dossier-head">
        <div>
          {onBack && (
            <button
              type="button"
              className="btn-text ja-back-inline"
              onClick={onBack}
            >
              ← {backLabel ?? l('Back', 'Tillbaka')}
            </button>
          )}
          <h2 id="ja-dossier-title">{name}</h2>
          <p className="ja-muted">
            {detail?.business_model === 'consulting'
              ? l('Consulting company', 'Konsultbolag')
              : detail?.business_model === 'staffing_recruitment'
                ? l('Staffing & recruitment', 'Bemanning & rekrytering')
                : detail?.business_model === 'public_sector'
                  ? l('Public sector', 'Offentlig sektor')
                  : isConsultancy
                    ? l('Consultancy / staffing', 'Konsult / bemanning')
                    : l('Direct employer', 'Direkt arbetsgivare')}
            {detail?.industry && detail.industry !== 'Unknown'
              ? ` · ${detail.industry}`
              : ` · ${l(...(SECTORS[sector] ?? SECTORS.other))}`}
            {org?.registered_date &&
              ` · ${l(`Founded ${org.registered_date.slice(0, 4)}`, `Grundat ${org.registered_date.slice(0, 4)}`)}`}
            {(detail?.primary_municipality ?? org?.hq_city) &&
              ` · ${detail?.primary_municipality ?? org?.hq_city}`}
            {` · ${orgNumber}`}
          </p>
          <div
            style={{
              display: 'flex',
              flexWrap: 'wrap',
              gap: '0.75rem',
              marginTop: '0.6rem',
            }}
          >
            <button
              type="button"
              className="btn-text"
              onClick={copyProfileLink}
            >
              {copied
                ? l('Link copied ✓', 'Länk kopierad ✓')
                : l('Copy profile link', 'Kopiera profillänk')}
            </button>
            {onFilterEmployerAds && openAds.length > 0 && (
              <button
                type="button"
                className="btn-text"
                onClick={() => onFilterEmployerAds(orgNumber)}
              >
                {l(
                  `View ${openAds.length} open ads on Map →`,
                  `Visa ${openAds.length} öppna annonser på Kartan →`,
                )}
              </button>
            )}
            {detail?.domain && https(`https://${detail.domain}`) && (
              <a
                className="btn-text"
                href={https(`https://${detail.domain}`)}
                target="_blank"
                rel="noreferrer"
              >
                {detail.domain} ↗
              </a>
            )}
          </div>
        </div>
      </div>

      {org?.insolvency_warning && (
        <p className="ja-stale" role="status">
          {l(
            'Bolagsverket reports deregistration or ongoing insolvency/restructuring.',
            'Bolagsverket anger avregistrering eller pågående avveckling/omstrukturering.',
          )}
        </p>
      )}

      <nav
        className="ja-dossier-tabs"
        aria-label={l('Employer sections', 'Företagsflikar')}
      >
        <button
          type="button"
          className="ja-tab"
          aria-pressed={sub === 'overview'}
          onClick={() => setSub('overview')}
        >
          {l('Overview', 'Översikt')}
        </button>
        <button
          type="button"
          className="ja-tab"
          aria-pressed={sub === 'ads'}
          onClick={() => setSub('ads')}
        >
          {l('Open ads', 'Öppna annonser')}{' '}
          <span className="ja-count">{openAds.length + positions.length}</span>
        </button>
        <button
          type="button"
          className="ja-tab"
          aria-pressed={sub === 'contracts'}
          onClick={() => setSub('contracts')}
        >
          {l('Contracts', 'Kontrakt')}{' '}
          <span className="ja-count">
            {detail?.contracts.award_count ?? awards.length}
          </span>
        </button>
        {hasFinancials && (
          <button
            type="button"
            className="ja-tab"
            aria-pressed={sub === 'financials'}
            onClick={() => setSub('financials')}
          >
            {l('Financials', 'Ekonomi')}
          </button>
        )}
      </nav>

      {sub === 'overview' && (
        <div className="ja-dossier-body">
          {stackMatch.stackSize > 0 && (
            <div
              className="ja-dossier-stats"
              aria-label={l('Your stack relevance', 'Din stackmatchning')}
            >
              <div>
                <div className="ja-stat-val ja-accent-num">
                  {stackMatch.overlapCount} / {stackMatch.stackSize}
                </div>
                <div className="ja-stat-label">
                  {stackMatch.overlapCount > 0
                    ? l(
                        `Stack skills matched: ${stackMatch.matchedSkills.join(', ')}`,
                        `Matchade tekniker: ${stackMatch.matchedSkills.join(', ')}`,
                      )
                    : l(
                        'No overlap with your current stack observed',
                        'Ingen överlappning med din valda stack observerad',
                      )}
                </div>
              </div>
              {detail && detail.junior.junior_ads_12m > 0 && (
                <div>
                  <div className="ja-stat-val">
                    {detail.junior.junior_ads_12m}
                  </div>
                  <div className="ja-stat-label">
                    {l(
                      `Junior/grad ads past 12m (${detail.junior.open_junior_count} open now)`,
                      `Junior/nyex-annonser 12 mån (${detail.junior.open_junior_count} öppna nu)`,
                    )}
                  </div>
                </div>
              )}
            </div>
          )}

          {detail &&
            (detail.junior.junior_ads_total > 0 ||
              detail.junior.internship_ads_12m > 0) && (
              <p className="ja-muted" style={{ marginTop: '0.5rem' }}>
                {l(
                  `Junior & early-career evidence: advertised ${detail.junior.junior_ads_12m} junior/graduate roles in the past 12 months (${detail.junior.junior_ads_total} historical${detail.junior.graduate_ads_12m > 0 ? `, including ${detail.junior.graduate_ads_12m} graduate/trainee` : ''}${detail.junior.internship_ads_12m > 0 ? `; plus ${detail.junior.internship_ads_12m} separate internship/LIA ads` : ''}).`,
                  `Junior- & nyexhistorik: annonserade ${detail.junior.junior_ads_12m} junior-/nyexroller senaste 12 månaderna (${detail.junior.junior_ads_total} historiskt${detail.junior.graduate_ads_12m > 0 ? `, varav ${detail.junior.graduate_ads_12m} trainee/nyex` : ''}${detail.junior.internship_ads_12m > 0 ? `; samt ${detail.junior.internship_ads_12m} separata praktik/LIA-annonser` : ''}).`,
                )}
                {detail.junior.top_junior_roles.length > 0 &&
                  ` ${l('Top junior roles:', 'Vanligaste juniorroller:')} ${detail.junior.top_junior_roles.map((r) => `${prettyRole(r.role)} (${r.count})`).join(', ')}.`}
              </p>
            )}

          {detail && detail.capabilities && detail.capabilities.length > 0 && (
            <p className="ja-muted" style={{ marginTop: '0.5rem' }}>
              <strong>
                {l('Observed hiring areas:', 'Observerade kompetensområden:')}
              </strong>{' '}
              {detail.capabilities
                .map((c) => {
                  const lbl: Record<string, [string, string]> = {
                    software_engineering: [
                      'Software Engineering',
                      'Mjukvaruutveckling',
                    ],
                    cloud_devops: ['Cloud & DevOps', 'Moln & DevOps'],
                    ai_ml: ['AI & Machine Learning', 'AI & Maskininlärning'],
                    cybersecurity: ['Cybersecurity', 'Cybersäkerhet'],
                    data_bi: ['Data Engineering & BI', 'Data Engineering & BI'],
                    recurring_junior: [
                      'Recurring Junior Hiring',
                      'Återkommande juniorroller',
                    ],
                  }
                  const name = lbl[c.capability]
                    ? l(...lbl[c.capability])
                    : c.capability
                  return `${name} (${c.ads} ${l('ads', 'annonser')})`
                })
                .join(' · ')}
            </p>
          )}

          {detail && (
            <p className="ja-muted" style={{ fontSize: '0.82rem' }}>
              {l(
                `Data & methodology: updated ${detail.provenance.as_of_date} · observed ads ${detail.provenance.first_ad_date ?? '—'} to ${detail.provenance.last_ad_date ?? '—'} · ${detail.provenance.financial_years_count} Bolagsverket financial year(s)${detail.sni_code ? ` · ${detail.sni_version ?? 'SNI 2025'} ${detail.sni_code}` : ''}${detail.business_model_source && detail.business_model_source !== 'unknown' ? ` · model source: ${detail.business_model_source}` : ''} · figures reflect observed advertisements and public filings, not confirmed hires.`,
                `Data & metod: uppdaterad ${detail.provenance.as_of_date} · observerade annonser ${detail.provenance.first_ad_date ?? '—'} till ${detail.provenance.last_ad_date ?? '—'} · ${detail.provenance.financial_years_count} årsredovisningar${detail.sni_code ? ` · ${detail.sni_version ?? 'SNI 2025'} ${detail.sni_code}` : ''}${detail.business_model_source && detail.business_model_source !== 'unknown' ? ` · klassificeringskälla: ${detail.business_model_source}` : ''} · siffror avser observerade annonser och offentliga handlingar, inte bekräftade anställningar.`,
              )}
            </p>
          )}

          <div className="ja-dossier-stats">
            <div>
              <div className="ja-stat-val">
                {openAds.length + positions.length}
              </div>
              <div className="ja-stat-label">
                {openSummary || l('Open right now', 'Öppna just nu')}
              </div>
            </div>
            {emp && (
              <div>
                <div className="ja-stat-val">{emp.ads.toLocaleString()}</div>
                <div className="ja-stat-label">
                  {l(
                    'Data/IT ads past 12 months',
                    'Data/IT-annonser senaste 12 mån',
                  )}
                </div>
              </div>
            )}
            {emp?.median_days_up != null && (
              <div>
                <div className="ja-stat-val">{emp.median_days_up}d</div>
                <div className="ja-stat-label">
                  {l('Median ad duration', 'Median tid annons ligger ute')}
                </div>
              </div>
            )}
            {signal && (
              <div>
                <div className="ja-stat-val ja-accent-num">
                  {signal.percent}%
                </div>
                <div className="ja-stat-label">
                  {l(
                    'Chance of a new ad in 60 days',
                    'Chans för ny annons inom 60 dagar',
                  )}
                </div>
              </div>
            )}
          </div>

          {(openAds.length > 0 || positions.length > 0) &&
            (() => {
              const needle = adFilter.trim().toLowerCase()
              const shownOpen = needle
                ? openAds.filter(
                    (r) =>
                      r.ad.headline.toLowerCase().includes(needle) ||
                      (r.ad.municipality ?? '')
                        .toLowerCase()
                        .includes(needle) ||
                      (r.features ?? []).some((f) =>
                        f.toLowerCase().includes(needle),
                      ),
                  )
                : openAds
              return (
                <section
                  className="ja-dossier-open-ads"
                  aria-labelledby="ja-dossier-open-title"
                >
                  <div className="ja-card-head">
                    <h3 id="ja-dossier-open-title">
                      {l('Open positions', 'Öppna roller')}{' '}
                      <span className="ja-count">
                        {shownOpen.length + (needle ? 0 : positions.length)}
                      </span>
                    </h3>
                    <div
                      style={{
                        display: 'flex',
                        gap: '0.6rem',
                        alignItems: 'center',
                      }}
                    >
                      {openAds.length >= 4 && (
                        <input
                          type="search"
                          className="jm-ed-select"
                          style={{ maxWidth: '14rem' }}
                          value={adFilter}
                          onChange={(e) => setAdFilter(e.target.value)}
                          placeholder={l(
                            'Filter roles or skills…',
                            'Filtrera roller eller teknik…',
                          )}
                          aria-label={l(
                            'Filter employer open positions',
                            'Filtrera arbetsgivarens öppna roller',
                          )}
                        />
                      )}
                      {openAds.length + positions.length > 8 && (
                        <button
                          type="button"
                          className="btn-text"
                          onClick={() => setSub('ads')}
                        >
                          {l(
                            `See all ${openAds.length + positions.length} →`,
                            `Se alla ${openAds.length + positions.length} →`,
                          )}
                        </button>
                      )}
                    </div>
                  </div>
                  <ul className="jb-brick-wall">
                    {shownOpen.slice(0, 8).map((r) => {
                      const tone = expTone(r.facts)
                      const badge = compactExpBadge(r.facts)
                      return (
                        <li key={r.ad.id}>
                          <BrickCard
                            tone={tone}
                            title={r.ad.headline}
                            subtitle={adSubtitle(r)}
                            tags={r.features?.slice(0, 3)}
                            metric={badge.num}
                            metricUnit={badge.unit}
                            onClick={() => onOpenAd(r.ad.id)}
                          />
                        </li>
                      )
                    })}
                    {!needle &&
                      shownOpen.length < 8 &&
                      positions.slice(0, 8 - shownOpen.length).map((p) => {
                        const safeUrl = https(p.url)
                        return (
                          <li key={p.url}>
                            <BrickCard
                              tone="junior"
                              title={p.title}
                              subtitle={
                                p.location ?? l('Career board', 'Karriärsida')
                              }
                              tags={[positionTag(p.role)]}
                              metric={safeUrl ? '↗' : undefined}
                              href={safeUrl ?? undefined}
                              external={Boolean(safeUrl)}
                            />
                          </li>
                        )
                      })}
                  </ul>
                </section>
              )
            })()}

          {onOpenContract && awards.length > 0 && (
            <section className="ja-dossier-contracts-preview">
              <div className="ja-card-head">
                <h3>
                  {l('Recent public contracts', 'Senaste offentliga kontrakt')}{' '}
                  <span className="ja-count">{awards.length}</span>
                </h3>
                <button
                  type="button"
                  className="btn-text"
                  onClick={() => setSub('contracts')}
                >
                  {l('All contracts →', 'Alla kontrakt →')}
                </button>
              </div>
              <ul className="jb-brick-wall">
                {awards.slice(0, 3).map((a) => (
                  <li key={a.publication_number}>
                    <BrickCard
                      tone={a.winners === 1 ? 'junior' : 'mid'}
                      title={
                        a.title ??
                        l('Public IT contract', 'Offentligt IT-kontrakt')
                      }
                      subtitle={`${a.buyer ?? '–'} · ${a.published}`}
                      tags={(a.skills ?? []).slice(0, 3).map((s) => s.skill)}
                      metric={a.winners === 1 ? '1w' : 'TED'}
                      onClick={() =>
                        onOpenContract(a.publication_number, orgNumber)
                      }
                    />
                  </li>
                ))}
              </ul>
            </section>
          )}

          <dl className="ja-company-facts ja-dossier-facts">
            {emp?.sni && emp.sni.length > 0 && (
              <div className="ja-fact-wide">
                <dt className="ja-label">{l('Industry', 'Bransch')}</dt>
                <dd lang="sv">
                  {[
                    ...new Set(
                      emp.sni.map((s) => s.text ?? s.code).filter(Boolean),
                    ),
                  ]
                    .slice(0, 2)
                    .join(' · ')}
                </dd>
              </div>
            )}
            {org?.business_description && (
              <div className="ja-fact-wide">
                <dt className="ja-label">
                  {l('Registered business', 'Verksamhetsbeskrivning')}
                </dt>
                <dd lang="sv">{org.business_description}</dd>
              </div>
            )}
            {emp && emp.roles.length > 0 && (
              <div>
                <dt className="ja-label">
                  {l('Main roles', 'Vanligaste roller')}
                </dt>
                <dd>
                  {emp.roles
                    .slice(0, 4)
                    .map(([r, n]) => `${prettyRole(r)} (${n})`)
                    .join(' · ')}
                </dd>
              </div>
            )}
            {emp && emp.municipalities.length > 0 && (
              <div>
                <dt className="ja-label">
                  {l('Main cities', 'Vanligaste orter')}
                </dt>
                <dd>
                  {emp.municipalities
                    .slice(0, 4)
                    .map(([m, n]) => `${m} (${n})`)
                    .join(' · ')}
                </dd>
              </div>
            )}
          </dl>

          {/* Internal tech team vs. Consultants signal */}
          <section
            className="ja-dossier-tech-team"
            aria-labelledby="ja-tech-team-title"
          >
            <h3 id="ja-tech-team-title" className="ja-label">
              {l(
                'Internal tech team vs. consultants',
                'Internt tech-team vs. konsulter',
              )}
            </h3>
            <ul className="jb-brick-wall">
              <li>
                <BrickCard
                  tone={techTeam.tone}
                  title={
                    techTeam.status === 'consultancy'
                      ? l(
                          'Consultancy / staffing firm',
                          'Konsult- eller bemanningsbolag',
                        )
                      : techTeam.status === 'internal'
                        ? l(
                            'Likely internal tech team',
                            'Troligen internt tech-team',
                          )
                        : techTeam.status === 'small'
                          ? l(
                              'Small or occasional tech hiring',
                              'Litet eller sällan eget tech-team',
                            )
                          : l(
                              'No direct tech ads recorded',
                              'Inga egna techannonser registrerade',
                            )
                  }
                  subtitle={
                    techTeam.status === 'external_or_none'
                      ? techTeam.isPrivateOrNonProfit
                        ? l(
                            '0 Data/IT ads (2021–2026). Likely outsourced or in sister companies; private/union orgs are outside public TED tenders.',
                            '0 Data/IT-annonser (2021–2026). Troligen konsulter eller systerbolag; privata/ideella org. syns ej i offentliga TED-upphandlingar.',
                          )
                        : l(
                            '0 Data/IT ads (2021–2026). Check IT vendors below for contracted consultancy delivery.',
                            '0 Data/IT-annonser (2021–2026). Se upphandlade IT-leverantörer nedan.',
                          )
                      : l(
                          `${techTeam.historicalTotal} Data/IT ads across ${techTeam.activeYears} yrs · ${techTeam.openTotal} open now`,
                          `${techTeam.historicalTotal} Data/IT-annonser under ${techTeam.activeYears} år · ${techTeam.openTotal} öppna nu`,
                        )
                  }
                  tags={
                    techTeam.topRoles.length > 0
                      ? techTeam.topRoles
                          .slice(0, 3)
                          .map(([r]) => prettyRole(r))
                      : techTeam.buyerVendors.length > 0
                        ? [
                            l(
                              `${techTeam.buyerVendors.length} IT vendors (TED)`,
                              `${techTeam.buyerVendors.length} IT-leverantörer (TED)`,
                            ),
                          ]
                        : undefined
                  }
                  metric={String(techTeam.historicalTotal)}
                  metricUnit={l('ads', 'ann.')}
                />
              </li>

              {techTeam.buyerVendors.slice(0, 5).map((v) => (
                <li key={v.orgNumber}>
                  <BrickCard
                    tone="mid"
                    title={v.name}
                    subtitle={
                      v.latestTitle ||
                      l('Won public IT tender', 'Vann offentlig IT-upphandling')
                    }
                    tags={[l('TED vendor', 'TED-leverantör')]}
                    metric={String(v.contracts)}
                    metricUnit={l('won', 'vunna')}
                    onClick={
                      onSelectOrg ? () => onSelectOrg(v.orgNumber) : undefined
                    }
                  />
                </li>
              ))}

              {techTeam.consultancyMentions.map((r) => (
                <li key={`mention-${r.ad.id}`}>
                  <BrickCard
                    tone="mid"
                    title={r.ad.headline}
                    subtitle={l(
                      `Consultancy ad via ${r.ad.employer ?? 'intermediary'}`,
                      `Konsultannons via ${r.ad.employer ?? 'konsultbolag'}`,
                    )}
                    tags={r.features?.slice(0, 3)}
                    metric="↗"
                    onClick={() => onOpenAd(r.ad.id)}
                  />
                </li>
              ))}
            </ul>
          </section>

          {emp && employersFile && (
            <div className="ja-company-charts">
              <figure className="ja-months ja-brick-months" data-series="ads">
                <div className="ja-months-head">
                  <span className="ja-label">
                    {l('New ads / month', 'Nya annonser / mån')}
                  </span>
                  <span className="ja-months-peak">
                    {l(`Peak ${topMonth}/mo`, `Topp ${topMonth}/mån`)}
                  </span>
                </div>
                <div className="ja-months-bars" aria-hidden="true">
                  {emp.months.map((n, i) => (
                    <span
                      key={employersFile.months[i]}
                      className="ja-month-col"
                      data-empty={n === 0 || undefined}
                      style={{
                        blockSize: `${n > 0 ? Math.max((n / topMonth) * 100, 6) : 3}%`,
                      }}
                      title={`${employersFile.months[i]}: ${n}`}
                    />
                  ))}
                </div>
                <div className="ja-months-axis" aria-hidden="true">
                  <span>{employersFile.months[0]}</span>
                  <span>{lastMonth}</span>
                </div>
                <figcaption className="visually-hidden">
                  {l(
                    `New ads/month (${employersFile.months[0]}–${lastMonth})`,
                    `Nya annonser/mån (${employersFile.months[0]}–${lastMonth})`,
                  )}
                </figcaption>
              </figure>
              {emp.hiring && employersFile.hiring && (
                <HiringYears
                  hiring={emp.hiring}
                  partial={employersFile.hiring.partial}
                />
              )}
            </div>
          )}

          {emp && emp.features.length > 0 && (
            <div>
              <p className="ja-label">
                {l('Core stack in its ads', 'Vanligaste tekniker i annonserna')}
              </p>
              <ul className="ja-inline-techs">
                {emp.features.map(([tech, n]) => (
                  <li key={tech}>
                    <button type="button" onClick={() => onSkill(tech)}>
                      {tech} <span className="ja-count">({n})</span>
                    </button>
                  </li>
                ))}
              </ul>
            </div>
          )}
        </div>
      )}

      {sub === 'ads' && (
        <div className="ja-dossier-body">
          {openAds.length === 0 && positions.length === 0 ? (
            <p className="ja-muted">
              {l(
                'No open Data/IT ads right now.',
                'Inga öppna Data/IT-annonser just nu.',
              )}
            </p>
          ) : (
            <ul className="jb-brick-wall">
              {openAds.map((r) => {
                const tone = expTone(r.facts)
                const badge = compactExpBadge(r.facts)
                return (
                  <li key={r.ad.id}>
                    <BrickCard
                      tone={tone}
                      title={r.ad.headline}
                      subtitle={adSubtitle(r)}
                      tags={r.features?.slice(0, 3)}
                      metric={badge.num}
                      metricUnit={badge.unit}
                      onClick={() => onOpenAd(r.ad.id)}
                    />
                  </li>
                )
              })}
              {positions.map((p) => {
                const safeUrl = https(p.url)
                return (
                  <li key={p.url}>
                    <BrickCard
                      tone="junior"
                      title={p.title}
                      subtitle={p.location ?? l('Career board', 'Karriärsida')}
                      tags={[positionTag(p.role)]}
                      metric={safeUrl ? '↗' : undefined}
                      href={safeUrl ?? undefined}
                      external={Boolean(safeUrl)}
                    />
                  </li>
                )
              })}
            </ul>
          )}
        </div>
      )}

      {sub === 'contracts' && (
        <div className="ja-dossier-body">
          {detail && detail.contracts.award_count > 0 && (
            <div className="ja-dossier-stats">
              <div>
                <div className="ja-stat-val">
                  {detail.contracts.award_count}
                </div>
                <div className="ja-stat-label">
                  {l(
                    `TED awards (${detail.contracts.awards_12m} in past 12m)`,
                    `TED-tilldelningar (${detail.contracts.awards_12m} senaste 12 mån)`,
                  )}
                </div>
              </div>
              <div>
                <div className="ja-stat-val">
                  {detail.contracts.direct_single_winner_count}
                </div>
                <div className="ja-stat-label">
                  {detail.contracts.single_winner_sek_total != null
                    ? l(
                        `Direct single-winner (${formatSekCompact(detail.contracts.single_winner_sek_total)})`,
                        `Direkt ensamvinnare (${formatSekCompact(detail.contracts.single_winner_sek_total)})`,
                      )
                    : l(
                        'Direct single-winner awards',
                        'Direkta ensamvinnartilldelningar',
                      )}
                </div>
              </div>
              <div>
                <div className="ja-stat-val">
                  {detail.contracts.framework_or_multi_winner_count}
                </div>
                <div className="ja-stat-label">
                  {l(
                    'Framework / multi-supplier (shared ceiling, not attributed 100%)',
                    'Ramavtal / flerleverantör (delat tak, ej tillskrivet 100 %)',
                  )}
                </div>
              </div>
              <div>
                <div className="ja-stat-val">
                  {detail.contracts.distinct_buyers}
                </div>
                <div className="ja-stat-label">
                  {l('Distinct public buyers', 'Unika offentliga köpare')}
                </div>
              </div>
            </div>
          )}
          {awards.length === 0 ? (
            <p className="ja-muted">
              {l(
                'No public TED contracts recorded for this organisation.',
                'Inga offentliga TED-kontrakt registrerade för den här organisationen.',
              )}
            </p>
          ) : (
            <>
              <dl className="ja-company-facts">
                <div className="ja-fact-wide">
                  <Awards awards={awards} />
                </div>
              </dl>
              {timelines.some(
                (t) => t.beforeAds.length > 0 || t.afterAds.length > 0,
              ) && (
                <section
                  className="ja-dossier-section"
                  aria-label={l(
                    'Observed job advertising before and after contracts',
                    'Observerad jobbannonsering före och efter kontrakt',
                  )}
                >
                  <h3>
                    {l(
                      'Job ads advertised before & after awards',
                      'Jobbannonser publicerade före och efter tilldelning',
                    )}
                  </h3>
                  <p className="ja-muted">
                    {l(
                      'Shows observed advertising timing around each award. “Advertised after award” records sequence only and does not confirm a specific contract hire.',
                      'Visar observerad annonsering kring varje tilldelning. ”Annonserad efter tilldelning” anger endast tidsföljd och bekräftar inte rekrytering till just det uppdraget.',
                    )}
                  </p>
                  {timelines
                    .filter(
                      (t) => t.beforeAds.length > 0 || t.afterAds.length > 0,
                    )
                    .slice(0, 6)
                    .map((t) => (
                      <div
                        key={t.award.publication_number}
                        className="nm-match-card"
                      >
                        <strong className="nm-job-title">
                          {t.contractTitle}
                        </strong>
                        <p className="nm-job-meta">
                          {t.award.buyer ??
                            l('Public buyer', 'Offentlig köpare')}
                          {t.referenceDate ? ` · ${day(t.referenceDate)}` : ''}
                          {' · '}
                          {t.contractKind === 'framework'
                            ? l('Framework agreement', 'Ramavtal')
                            : t.contractKind === 'call_off'
                              ? l('Call-off', 'Avrop')
                              : l('Award', 'Tilldelning')}
                        </p>
                        <ul className="ja-card-list">
                          {t.beforeAds
                            .slice(0, 3)
                            .map(({ row, daysBefore }) => (
                              <li key={`pre-${row.ad.id}`}>
                                <button
                                  type="button"
                                  className="ja-card-row"
                                  onClick={() => onOpenAd(row.ad.id)}
                                >
                                  <span className="ja-card-row-main">
                                    <strong>{row.ad.headline}</strong>
                                    <span className="ja-muted">
                                      {l(
                                        `Advertised ${daysBefore} days before award`,
                                        `Annonserad ${daysBefore} dagar före tilldelning`,
                                      )}
                                    </span>
                                  </span>
                                </button>
                              </li>
                            ))}
                          {t.afterAds.slice(0, 5).map(({ row, link }) => (
                            <li key={`post-${row.ad.id}`}>
                              <button
                                type="button"
                                className="ja-card-row"
                                onClick={() => onOpenAd(row.ad.id)}
                              >
                                <span className="ja-card-row-main">
                                  <strong>{row.ad.headline}</strong>
                                  <span className="ja-muted">
                                    {evidenceLevelLabel(link.level)}
                                    {intervalLabel(link)
                                      ? ` · ${intervalLabel(link)}`
                                      : ''}
                                  </span>
                                </span>
                              </button>
                            </li>
                          ))}
                        </ul>
                      </div>
                    ))}
                </section>
              )}
            </>
          )}
        </div>
      )}

      {sub === 'financials' && (
        <div className="ja-dossier-body">
          {sector === 'public' &&
            (!detail || detail.financials.years_available === 0) &&
            (!emp?.years || emp.years.length === 0) && (
              <p className="ja-muted" role="status">
                {l(
                  'Public-sector organisation (municipality, region, or government agency) — exempt from corporate Bolagsverket annual reports.',
                  'Offentlig organisation (kommun, region eller myndighet) — undantagen från Bolagsverkets årsredovisningar för aktiebolag.',
                )}
              </p>
            )}
          {detail && detail.financials.years_available > 0 && (
            <div className="ja-dossier-stats">
              <div>
                <div className="ja-stat-val">
                  {formatSekCompact(detail.financials.latest_revenue)}
                </div>
                <div className="ja-stat-label">
                  {l(
                    `Latest revenue (${detail.financials.latest_report_year ?? '—'})${detail.financials.is_comparable_yoy && detail.financials.revenue_yoy_pct != null ? ` · YoY ${formatPctSigned(detail.financials.revenue_yoy_pct)}` : ''}`,
                    `Senaste omsättning (${detail.financials.latest_report_year ?? '—'})${detail.financials.is_comparable_yoy && detail.financials.revenue_yoy_pct != null ? ` · YoY ${formatPctSigned(detail.financials.revenue_yoy_pct)}` : ''}`,
                  )}
                </div>
              </div>
              <div>
                <div className="ja-stat-val">
                  {detail.financials.latest_employees != null
                    ? Math.round(
                        detail.financials.latest_employees,
                      ).toLocaleString()
                    : '—'}
                </div>
                <div className="ja-stat-label">
                  {l(
                    `Average employees${detail.financials.is_comparable_yoy && detail.financials.employees_yoy_pct != null ? ` · YoY ${formatPctSigned(detail.financials.employees_yoy_pct)}` : ''}`,
                    `Medelantal anställda${detail.financials.is_comparable_yoy && detail.financials.employees_yoy_pct != null ? ` · YoY ${formatPctSigned(detail.financials.employees_yoy_pct)}` : ''}`,
                  )}
                </div>
              </div>
              {detail.financials.profit_margin != null && (
                <div>
                  <div className="ja-stat-val">
                    {formatPctSigned(detail.financials.profit_margin)}
                  </div>
                  <div className="ja-stat-label">
                    {l('Net profit margin', 'Nettovinstmarginal')}
                  </div>
                </div>
              )}
              {detail.financials.revenue_per_employee != null && (
                <div>
                  <div className="ja-stat-val">
                    {formatSekCompact(detail.financials.revenue_per_employee)}
                  </div>
                  <div className="ja-stat-label">
                    {l('Revenue per employee', 'Omsättning per anställd')}
                  </div>
                </div>
              )}
            </div>
          )}
          {emp?.years && emp.years.length > 0 && (
            <CompanyYears years={emp.years} />
          )}
          {emp?.section &&
            employersFile?.varsel?.sections[emp.section.code] && (
              <IndustryVarsel
                name={emp.section.text}
                months={employersFile.varsel.months}
                counts={employersFile.varsel.sections[emp.section.code].months}
              />
            )}
        </div>
      )}
    </article>
  )
}
