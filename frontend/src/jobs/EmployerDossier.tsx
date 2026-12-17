/**
 * Dedicated tabbed Company Dossier for the Employers view: Overview, Open ads, Contracts, and
 * Financials. Clean typographic tabs, plain-English hiring outlook, and scannable facts.
 */
import { useMemo, useState } from 'react'
import { l } from '../i18n'
import BrickCard from './BrickCard'
import CompanyYears, { HiringYears, IndustryVarsel } from './CompanyYears'
import {
  buildEmployerTimelines,
  evidenceLevelLabel,
  intervalLabel,
} from './contractLinks'
import { https, type Row } from './data'
import { day, expLabel, expTone } from './labels'
import {
  ROLE_NAMES,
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

const prettyRole = (r: string) =>
  ROLE_NAMES[r]
    ? l(...ROLE_NAMES[r])
    : r.replace(/_/g, ' ').replace(/\b\w/g, (ch) => ch.toUpperCase())

type DossierTab = 'overview' | 'ads' | 'contracts' | 'financials'

type Props = {
  orgNumber: string
  org?: Organisation
  emp?: Employer
  employersFile?: Employers
  orgsFile?: Organisations
  signal?: Signals['employers'][string]
  openAds: Row[]
  allRows?: Row[]
  onOpenAd: (id: string) => void
  onSelectOrg?: (orgNumber: string) => void
  onSkill: (name: string) => void
  onBack?: () => void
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
  org,
  emp,
  employersFile,
  orgsFile,
  signal,
  openAds,
  allRows = [],
  onOpenAd,
  onSelectOrg,
  onSkill,
  onBack,
}: Props) {
  const [sub, setSub] = useState<DossierTab>('overview')
  const timelines = useMemo(
    () => (org ? buildEmployerTimelines(orgNumber, org, openAds) : []),
    [orgNumber, org, openAds],
  )
  const name = org?.name ?? emp?.name ?? orgNumber
  const sector = org?.sector ?? emp?.sector ?? 'other'
  const isConsultancy = Boolean(org?.intermediary ?? emp?.intermediary)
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
      : (org?.open?.ads ?? emp?.open ?? 0)
  const elsewhereOpen =
    openAds.length > 0
      ? openAds.filter((r) => r.source_kind !== 'platsbanken').length
      : (org?.open?.elsewhere ?? 0)
  const hasFinancials = Boolean(
    (emp?.years && emp.years.length > 0) ||
    (emp?.section && employersFile?.varsel?.sections[emp.section.code]),
  )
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
              ← {l('Back', 'Tillbaka')}
            </button>
          )}
          <h2 id="ja-dossier-title">{name}</h2>
          <p className="ja-muted">
            {isConsultancy
              ? l('Consultancy / staffing', 'Konsult / bemanning')
              : l('Direct employer', 'Direkt arbetsgivare')}
            {` · ${l(...SECTORS[sector])}`}
            {org?.registered_date &&
              ` · ${l(`Founded ${org.registered_date.slice(0, 4)}`, `Grundat ${org.registered_date.slice(0, 4)}`)}`}
            {org?.hq_city && ` · ${org.hq_city}`}
            {` · ${orgNumber}`}
          </p>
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
          <span className="ja-count">{awards.length}</span>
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

          {(openAds.length > 0 || positions.length > 0) && (
            <section
              className="ja-dossier-open-ads"
              aria-labelledby="ja-dossier-open-title"
            >
              <div className="ja-card-head">
                <h3 id="ja-dossier-open-title">
                  {l('Open ads', 'Öppna annonser')}{' '}
                  <span className="ja-count">
                    {openAds.length + positions.length}
                  </span>
                </h3>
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
              <ul className="jb-brick-wall">
                {openAds.slice(0, 8).map((r) => {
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
                {openAds.length < 8 &&
                  positions.slice(0, 8 - openAds.length).map((p) => {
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
