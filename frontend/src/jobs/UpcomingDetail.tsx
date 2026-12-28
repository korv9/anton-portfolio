/**
 * Internal detail view for Upcoming bricks (contracts, career-board positions, hiring signals).
 * Shows only real verified data fields, clearly distinguishes verified contract facts from
 * historical advertising activity and inferred recruitment signals, and keeps external
 * navigation strictly behind an explicit "View original source ↗" action.
 */
import { l } from '../i18n'
import { loaded, useJson } from '../useJson'
import BrickCard from './BrickCard'
import { buildEmployerTimelines } from './contractLinks'
import {
  https,
  type Award,
  type ContractMatchesFile,
  type Employers,
  type Organisations,
  type Row,
  type Signals,
} from './model'
import { prettyRole } from './labels'

export type UpcomingDetailProps = {
  item: string
  orgs: Organisations
  employers?: Employers
  signals?: Signals
  rows: Row[]
  backLabel?: string
  onBack: () => void
  onEmployer: (orgNumber: string) => void
  onOpenAd: (id: string) => void
  onExploreJobs: (orgNumber: string) => void
}

function formatMoney(
  value: number | null,
  currency: string | null,
): string | null {
  if (value == null || !Number.isFinite(value)) return null
  const c = currency || 'SEK'
  if (value >= 1_000_000) {
    return `${(value / 1_000_000).toLocaleString('sv-SE', { maximumFractionDigits: 1 })} M ${c}`
  }
  return `${Math.round(value).toLocaleString('sv-SE')} ${c}`
}

function formatPlace(a: Award): string {
  if (!a.place) return l('Not specified', 'Ej angivet')
  if (a.place.scope === 'national')
    return l('Sweden (national)', 'Sverige (nationellt)')
  if (a.place.scope === 'eea') return l('EEA / EU', 'EES / EU')
  if (a.place.counties?.length) return a.place.counties.join(', ')
  return l('Not specified', 'Ej angivet')
}

export default function UpcomingDetail({
  item,
  orgs,
  employers,
  signals,
  rows,
  backLabel,
  onBack,
  onEmployer,
  onOpenAd,
  onExploreJobs,
}: UpcomingDetailProps) {
  const contractMatchesFile = loaded(
    useJson<ContractMatchesFile>('job-assistant/contract-matches.json'),
  )
  const parts = item.split('::')
  const kind = parts[0]

  if (kind === 'contract' && parts.length >= 3) {
    const pubNum = parts[1]
    const orgId = parts[2]
    const org = orgs.organisations[orgId]
    const award = org?.awards?.find((a) => a.publication_number === pubNum)
    if (!org || !award) {
      return (
        <article className="ja-detail ja-upcoming-detail">
          <button type="button" className="btn-text ja-back" onClick={onBack}>
            ← {backLabel ?? l('Back to Upcoming', 'Tillbaka till Kommande')}
          </button>
          <p className="ja-empty">
            {l(
              'This contract could not be found in the current release.',
              'Kontraktet hittades inte i aktuell data.',
            )}
          </p>
        </article>
      )
    }

    const emp = employers?.employers[orgId]
    const sig = signals?.employers[orgId]
    const openAds = rows.filter(
      (r) => r.ad.organisation_number === orgId && !r.ad.expired,
    )
    const timelines = buildEmployerTimelines(orgId, org, openAds)
    const noticeTimeline = timelines.find(
      (t) => t.award.publication_number === pubNum,
    )
    const money = formatMoney(award.value, award.currency)
    const tedUrl =
      https(award.url) ??
      `https://ted.europa.eu/en/notice/-/detail/${encodeURIComponent(award.publication_number)}`
    const roleLabels = (award.roles ?? []).map(([r, ev]) => ({
      role: prettyRole(r),
      evidence: ev,
    }))
    const noticeSkills = (award.skills ?? []).map((s) => s.skill)
    const orgSkills = (org.skills?.asked ?? []).slice(0, 8).map(([s]) => s)
    const contractKey = `${pubNum}::${orgId}`
    const contractIntel = contractMatchesFile?.by_contract[contractKey]
    const baseline = contractMatchesFile?.baselines[orgId]
    const tierBadge = (tier: string) =>
      tier === 'verified_reference'
        ? l('Verified reference', 'Verifierad referens')
        : tier === 'strong_inferred'
          ? l('Strong indicator', 'Stark indikator')
          : l('Weak indicator', 'Svag indikator')

    const coSuppliers = Object.entries(orgs.organisations)
      .filter(([, o]) => o.awards.some((a) => a.publication_number === pubNum))
      .map(([id, o]) => ({
        id,
        name: o.name,
        openAds: o.open.ads + (o.open.career_board ?? 0),
      }))
      .sort(
        (a, b) =>
          (a.id === orgId ? -1 : b.id === orgId ? 1 : 0) ||
          b.openAds - a.openAds ||
          a.name.localeCompare(b.name, 'sv'),
      )
    const uniqueRoleLabels = [...new Set(roleLabels.map((r) => r.role))]

    return (
      <article
        className="ja-detail ja-upcoming-detail"
        aria-labelledby="ja-upcoming-detail-title"
      >
        <button type="button" className="btn-text ja-back" onClick={onBack}>
          ← {backLabel ?? l('Back to Upcoming', 'Tillbaka till Kommande')}
        </button>

        <header className="ja-detail-head">
          <h2 id="ja-upcoming-detail-title">
            {award.title ??
              l('Public IT procurement award', 'Offentlig IT-upphandling')}
          </h2>
          <div className="ja-employer-row">
            <p className="ja-employer">
              <strong>{org.name}</strong>
              {coSuppliers.length > 1 &&
                ` (+${coSuppliers.length - 1} ${l('other suppliers', 'andra leverantörer')})`}
              {award.buyer && ` · ${l('Buyer', 'Köpare')}: ${award.buyer}`}
              {` · ${formatPlace(award)}`}
            </p>
          </div>
          <ul
            className="ja-meta-badges"
            aria-label={l('Contract classification', 'Kontraktsklassificering')}
          >
            <li className="ja-badge">
              {award.kind === 'framework'
                ? l('Framework agreement', 'Ramavtal')
                : award.kind === 'signed'
                  ? l('Signed contract', 'Signerat kontrakt')
                  : l('Award notice', 'Tilldelningsbeslut')}
            </li>
            {award.winners != null && (
              <li className="ja-badge">
                {award.winners === 1
                  ? l('Single awarded supplier', 'Ensam leverantör')
                  : l(
                      `${award.winners} awarded suppliers`,
                      `${award.winners} tilldelade leverantörer`,
                    )}
              </li>
            )}
            {money && <li className="ja-badge">{money}</li>}
          </ul>
        </header>

        <div className="ja-detail-main">
          {coSuppliers.length > 1 && (
            <section className="ja-section">
              <h3>
                {l(
                  `Awarded suppliers (${Math.max(award.winners ?? 0, coSuppliers.length)})`,
                  `Tilldelade leverantörer (${Math.max(award.winners ?? 0, coSuppliers.length)})`,
                )}
              </h3>
              <ul className="ja-tags">
                {coSuppliers.slice(0, 12).map((sup) => (
                  <li key={sup.id}>
                    <button
                      type="button"
                      className="btn-text"
                      style={{ minHeight: 'auto', padding: '2px 0' }}
                      onClick={() => onEmployer(sup.id)}
                    >
                      {sup.name}
                      {sup.openAds > 0 ? ` (${sup.openAds})` : ''}
                    </button>
                  </li>
                ))}
              </ul>
            </section>
          )}

          {award.lot_titles && award.lot_titles.some((lt) => lt.title) && (
            <section className="ja-section">
              <h3>{l('Awarded lots', 'Tilldelade delområden')}</h3>
              <ul className="ja-bullet-list">
                {award.lot_titles
                  .filter((lt) => lt.title)
                  .slice(0, 8)
                  .map((lt) => (
                    <li key={lt.id}>{lt.title}</li>
                  ))}
              </ul>
            </section>
          )}

          {(noticeSkills.length > 0 ||
            uniqueRoleLabels.length > 0 ||
            orgSkills.length > 0) && (
            <section className="ja-section">
              <h3>
                {l('Work areas & technologies', 'Arbetsområden & tekniker')}
              </h3>
              {noticeSkills.length > 0 && (
                <div className="ja-skill-group">
                  <p className="ja-label">
                    {l(
                      'Explicitly mentioned in contract notice',
                      'Uttryckligen nämnt i upphandlingsannonsen',
                    )}
                  </p>
                  <ul className="ja-tags">
                    {noticeSkills.map((s) => (
                      <li key={s}>
                        <span>{s}</span>
                      </li>
                    ))}
                  </ul>
                </div>
              )}
              {uniqueRoleLabels.length > 0 && (
                <div className="ja-skill-group">
                  <p className="ja-label">
                    {l(
                      'Inferred occupational relevance',
                      'Härledda yrkesområden',
                    )}
                  </p>
                  <ul className="ja-tags">
                    {uniqueRoleLabels.map((role) => (
                      <li key={role}>
                        <span>{role}</span>
                      </li>
                    ))}
                  </ul>
                </div>
              )}
              {orgSkills.length > 0 && (
                <div className="ja-skill-group">
                  <p className="ja-label">
                    {l(
                      `Historically requested by ${org.name}`,
                      `Historiskt efterfrågat av ${org.name}`,
                    )}
                  </p>
                  <ul className="ja-tags">
                    {orgSkills.map((s) => (
                      <li key={s}>
                        <span>{s}</span>
                      </li>
                    ))}
                  </ul>
                </div>
              )}
            </section>
          )}

          {baseline && (
            <section className="ja-section">
              <h3>
                {l(
                  'Historical advertising behaviour vs baseline',
                  'Historiskt annonsbeteende mot baslinje',
                )}
              </h3>
              <p className="ja-prose-muted">
                {l(
                  `Across ${baseline.eligible_awards} point-in-time eligible TED awards for ${org.name} (${baseline.window}), Data/IT ads appeared within 60 days after publication in ${baseline.post_60d_pct}% of awards (${baseline.followed_within_60d}/${baseline.eligible_awards}, avg ${baseline.avg_post_ads_60d} ads) versus ${baseline.pre_60d_pct}% in the 60 days immediately before (${baseline.baseline_pre_60d}/${baseline.eligible_awards}, avg ${baseline.avg_pre_ads_60d} ads; ${baseline.diff_pp >= 0 ? '+' : ''}${baseline.diff_pp} pp). This is observed historical frequency, not proof of contract-driven hiring.`,
                  `Bland ${baseline.eligible_awards} tidpunktssäkra TED-tilldelningar för ${org.name} (${baseline.window}) publicerades Data/IT-annonser inom 60 dagar efter publicering i ${baseline.post_60d_pct}% av fallen (${baseline.followed_within_60d}/${baseline.eligible_awards}, snitt ${baseline.avg_post_ads_60d} annonser) jämfört med ${baseline.pre_60d_pct}% under de 60 dagarna före (${baseline.baseline_pre_60d}/${baseline.eligible_awards}, snitt ${baseline.avg_pre_ads_60d} annonser; ${baseline.diff_pp >= 0 ? '+' : ''}${baseline.diff_pp} pp). Detta är observerad historik, inte bevis på kontraktsdriven rekrytering.`,
                )}
              </p>
            </section>
          )}

          {contractIntel &&
            (contractIntel.matches.length > 0 ||
              contractIntel.pre_award_count > 0) && (
              <section className="ja-section">
                <h3>
                  {l(
                    'Award-to-advertising timeline (non-causal)',
                    'Tidslinje tilldelning till annonsering (ej kausal)',
                  )}
                </h3>
                <p className="ja-prose-muted">
                  {l(
                    `Anchored strictly on TED publication date (${award.published ?? '—'}). ${contractIntel.pre_award_count} Data/IT ad(s) were published in the 30 days before publication and ${contractIntel.matches.length} matched post-publication ad(s) are shown below.`,
                    `Förankrad i TED-publiceringsdatum (${award.published ?? '—'}). ${contractIntel.pre_award_count} Data/IT-annons(er) publicerades 30 dagar före publicering och ${contractIntel.matches.length} matchade annonser efter publicering visas nedan.`,
                  )}
                </p>
                {contractIntel.matches.length > 0 && (
                  <ul className="ja-bullet-list">
                    {contractIntel.matches.map((m) => (
                      <li key={m.canonical_job_id}>
                        {m.is_open ? (
                          <button
                            type="button"
                            className="btn-text"
                            onClick={() => onOpenAd(m.ad_id)}
                          >
                            {m.headline}
                          </button>
                        ) : (
                          <span>{m.headline}</span>
                        )}{' '}
                        <span className="ja-muted">
                          · +{m.days_after_award}d ·{' '}
                          {tierBadge(m.evidence_tier)}
                          {m.matched_skills.length > 0
                            ? ` · ${m.matched_skills.join(', ')}`
                            : ''}
                          {m.competing_contracts_count > 1
                            ? ` · ${l(`${m.competing_contracts_count} overlapping awards`, `${m.competing_contracts_count} överlappande kontrakt`)}`
                            : ''}
                        </span>
                      </li>
                    ))}
                  </ul>
                )}
              </section>
            )}

          {sig && (
            <section className="ja-section">
              <h3>
                {l(
                  'Recruitment signal (inferred)',
                  'Rekryteringssignal (indikator)',
                )}
              </h3>
              <p className="ja-prose-muted">
                {l(
                  `Historical activity model estimates a ${sig.percent}% 60-day new-advertisement signal for ${org.name}. This is a statistical indicator from observed past ads, not a confirmed hiring plan.`,
                  `Historisk aktivitetsmodell beräknar en ${sig.percent}% 60-dagarssignal för nya annonser hos ${org.name}. Detta är en statistisk indikator från tidigare annonser, inte en bekräftad rekryteringsplan.`,
                )}
              </p>
              {sig.reasons && sig.reasons.length > 0 && (
                <ul className="ja-bullet-list">
                  {sig.reasons.slice(0, 4).map((r) => (
                    <li key={r}>{r}</li>
                  ))}
                </ul>
              )}
            </section>
          )}

          <section className="ja-section">
            <h3>
              {l(
                `Related open jobs at ${org.name} (${openAds.length})`,
                `Relaterade öppna jobb hos ${org.name} (${openAds.length})`,
              )}
            </h3>
            {openAds.length > 0 ? (
              <ul className="jb-brick-wall">
                {openAds.slice(0, 8).map((r) => (
                  <li key={r.ad.id}>
                    <BrickCard
                      tone={
                        r.facts?.experience_level === 'junior'
                          ? 'junior'
                          : r.facts?.experience_level === 'senior'
                            ? 'senior'
                            : 'mid'
                      }
                      title={r.ad.headline}
                      subtitle={[
                        r.ad.municipality,
                        r.ad.published?.slice(0, 10),
                      ]
                        .filter(Boolean)
                        .join(' · ')}
                      tags={(r.features ?? []).slice(0, 3)}
                      onClick={() => onOpenAd(r.ad.id)}
                    />
                  </li>
                ))}
              </ul>
            ) : (
              <p className="ja-prose-muted">
                {emp && emp.ads > 0
                  ? l(
                      `No open Data/IT roles right now. Observed ${emp.ads} Data/IT ads over the past 12 months.`,
                      `Inga öppna Data/IT-roller just nu. Observerade ${emp.ads} Data/IT-annonser senaste 12 månaderna.`,
                    )
                  : l(
                      'No open Data/IT roles observed right now.',
                      'Inga öppna Data/IT-roller observerade just nu.',
                    )}
              </p>
            )}
            {noticeTimeline && noticeTimeline.afterAds.length > 0 && (
              <p className="ja-prose-muted">
                {l(
                  `${noticeTimeline.afterAds.length} open ad(s) published after this award date (temporal correlation, not confirmed contract staffing).`,
                  `${noticeTimeline.afterAds.length} öppen annons publicerad efter tilldelningsdatumet (tidsmässigt samband, ej bekräftad kontraktsbemanning).`,
                )}
              </p>
            )}
          </section>
        </div>

        <div className="ja-detail-rail">
          <aside
            className="ja-facts"
            aria-label={l('Contract facts', 'Kontraktsfakta')}
          >
            <dl>
              <div>
                <dt className="ja-label">{l('Published', 'Publicerad')}</dt>
                <dd>{award.published}</dd>
              </div>
              {money && (
                <div>
                  <dt className="ja-label">
                    {l('Awarded value', 'Tilldelat värde')}
                  </dt>
                  <dd>{money}</dd>
                </div>
              )}
              {emp && (
                <div>
                  <dt className="ja-label">
                    {l(
                      'Supplier IT ads (12m)',
                      'Leverantörens IT-annonser (12 mån)',
                    )}
                  </dt>
                  <dd>{emp.ads}</dd>
                </div>
              )}
            </dl>
            <div className="ja-actions">
              <button
                type="button"
                className="btn"
                onClick={() => onEmployer(orgId)}
              >
                {l('View employer →', 'Visa arbetsgivare →')}
              </button>
              <button
                type="button"
                className="btn-quiet"
                onClick={() => onExploreJobs(orgId)}
              >
                {l('Related jobs →', 'Relaterade jobb →')}
              </button>
              <a
                className="btn-text"
                href={tedUrl}
                target="_blank"
                rel="noopener noreferrer"
              >
                {l('Original notice ↗', 'Originalannons ↗')}
              </a>
            </div>
            <details className="ja-details-fold">
              <summary>
                {l(
                  'Source & procurement metadata',
                  'Källa & upphandlingsmetadata',
                )}
              </summary>
              <dl>
                <div>
                  <dt className="ja-label">
                    {l('TED notice', 'TED-referens')}
                  </dt>
                  <dd>{award.publication_number}</dd>
                </div>
                <div>
                  <dt className="ja-label">{l('Org. number', 'Org.nr')}</dt>
                  <dd>{orgId}</dd>
                </div>
                {award.decided && (
                  <div>
                    <dt className="ja-label">
                      {l('Award decision', 'Tilldelningsbeslut')}
                    </dt>
                    <dd>{award.decided}</dd>
                  </div>
                )}
                {award.signed && (
                  <div>
                    <dt className="ja-label">
                      {l('Contract signed', 'Avtal signerat')}
                    </dt>
                    <dd>{award.signed}</dd>
                  </div>
                )}
              </dl>
            </details>
          </aside>
        </div>
      </article>
    )
  }

  if (kind === 'pos' && parts.length >= 3) {
    const orgId = parts[1]
    const posIdx = Number(parts[2])
    const org = orgs.organisations[orgId]
    const pos = org?.positions?.[posIdx]
    if (!org || !pos) {
      return (
        <article className="ja-detail ja-upcoming-detail">
          <button type="button" className="btn-text ja-back" onClick={onBack}>
            ← {backLabel ?? l('Back to Upcoming', 'Tillbaka till Kommande')}
          </button>
          <p className="ja-empty">
            {l(
              'This career-board position is no longer listed.',
              'Karriärsidestjänsten finns inte längre kvar.',
            )}
          </p>
        </article>
      )
    }

    const emp = employers?.employers[orgId]
    const openAds = rows.filter(
      (r) => r.ad.organisation_number === orgId && !r.ad.expired,
    )
    const sourceUrl = https(pos.url)
    const place =
      [pos.municipality, pos.county].filter(Boolean).join(', ') ||
      pos.location ||
      l('Sweden', 'Sverige')
    const orgSkills = (org.skills?.asked ?? []).slice(0, 8).map(([s]) => s)

    return (
      <article
        className="ja-detail ja-upcoming-detail"
        aria-labelledby="ja-upcoming-detail-title"
      >
        <button type="button" className="btn-text ja-back" onClick={onBack}>
          ← {backLabel ?? l('Back to Upcoming', 'Tillbaka till Kommande')}
        </button>

        <header className="ja-detail-head">
          <h2 id="ja-upcoming-detail-title">{pos.title}</h2>
          <div className="ja-employer-row">
            <p className="ja-employer">
              <strong>{org.name}</strong> · {place}
            </p>
          </div>
          <ul className="ja-meta-badges">
            <li className="ja-badge">
              {l('Direct career page', 'Direkt karriärsida')}
            </li>
            {pos.role && <li className="ja-badge">{prettyRole(pos.role)}</li>}
            {pos.first_seen && (
              <li className="ja-badge">
                {l(
                  `First seen ${pos.first_seen}`,
                  `Först sedd ${pos.first_seen}`,
                )}
              </li>
            )}
          </ul>
        </header>

        <div className="ja-detail-main">
          {orgSkills.length > 0 && (
            <section className="ja-section">
              <h3>
                {l(
                  'Employer technology history',
                  'Arbetsgivarens teknikhistorik',
                )}
              </h3>
              <ul className="ja-tags">
                {orgSkills.map((s) => (
                  <li key={s}>
                    <span>{s}</span>
                  </li>
                ))}
              </ul>
            </section>
          )}

          {openAds.length > 0 && (
            <section className="ja-section">
              <h3>
                {l(
                  `Open Data/IT roles at ${org.name} (${openAds.length})`,
                  `Öppna Data/IT-roller hos ${org.name} (${openAds.length})`,
                )}
              </h3>
              <ul className="jb-brick-wall">
                {openAds.slice(0, 6).map((r) => (
                  <li key={r.ad.id}>
                    <BrickCard
                      tone={
                        r.facts?.experience_level === 'junior'
                          ? 'junior'
                          : r.facts?.experience_level === 'senior'
                            ? 'senior'
                            : 'mid'
                      }
                      title={r.ad.headline}
                      subtitle={[
                        r.ad.municipality,
                        r.ad.published?.slice(0, 10),
                      ]
                        .filter(Boolean)
                        .join(' · ')}
                      tags={(r.features ?? []).slice(0, 3)}
                      onClick={() => onOpenAd(r.ad.id)}
                    />
                  </li>
                ))}
              </ul>
            </section>
          )}
        </div>

        <div className="ja-detail-rail">
          <aside
            className="ja-facts"
            aria-label={l('Position facts', 'Tjänstefakta')}
          >
            <dl>
              <div>
                <dt className="ja-label">{l('Location', 'Plats')}</dt>
                <dd>{place}</dd>
              </div>
              {pos.first_seen && (
                <div>
                  <dt className="ja-label">
                    {l('First observed', 'Först observerad')}
                  </dt>
                  <dd>{pos.first_seen}</dd>
                </div>
              )}
              {emp && (
                <div>
                  <dt className="ja-label">
                    {l(
                      'Historical IT ads (12m)',
                      'Historiska IT-annonser (12 mån)',
                    )}
                  </dt>
                  <dd>{emp.ads}</dd>
                </div>
              )}
            </dl>
            <div className="ja-actions">
              <button
                type="button"
                className="btn"
                onClick={() => onEmployer(orgId)}
              >
                {l('View employer →', 'Visa arbetsgivare →')}
              </button>
              <button
                type="button"
                className="btn-quiet"
                onClick={() => onExploreJobs(orgId)}
              >
                {l('Related jobs →', 'Relaterade jobb →')}
              </button>
              {sourceUrl && (
                <a
                  className="btn-text"
                  href={sourceUrl}
                  target="_blank"
                  rel="noopener noreferrer"
                >
                  {l('Original source ↗', 'Originalkälla ↗')}
                </a>
              )}
            </div>
          </aside>
        </div>
      </article>
    )
  }

  if (kind === 'signal' && parts.length >= 2) {
    const orgId = parts[1]
    const sig = signals?.employers[orgId]
    const emp = employers?.employers[orgId]
    if (!sig) {
      return (
        <article className="ja-detail ja-upcoming-detail">
          <button type="button" className="btn-text ja-back" onClick={onBack}>
            ← {backLabel ?? l('Back to Upcoming', 'Tillbaka till Kommande')}
          </button>
          <p className="ja-empty">
            {l('Signal unavailable.', 'Signalen kunde inte hittas.')}
          </p>
        </article>
      )
    }
    const openAds = rows.filter(
      (r) => r.ad.organisation_number === orgId && !r.ad.expired,
    )
    return (
      <article
        className="ja-detail ja-upcoming-detail"
        aria-labelledby="ja-upcoming-detail-title"
      >
        <button type="button" className="btn-text ja-back" onClick={onBack}>
          ← {backLabel ?? l('Back to Upcoming', 'Tillbaka till Kommande')}
        </button>
        <header className="ja-detail-head">
          <h2 id="ja-upcoming-detail-title">{sig.name}</h2>
          <div className="ja-employer-row">
            <p className="ja-employer">
              {l(
                `Historical advertising cadence signal (${sig.open} open roles now)`,
                `Historisk annonseringssignal (${sig.open} öppna roller nu)`,
              )}
            </p>
          </div>
        </header>
        <div className="ja-detail-main">
          <section className="ja-section">
            <h3>
              {l(
                'Signal basis (inferred from historical ads)',
                'Signalgrund (härledd från historiska annonser)',
              )}
            </h3>
            <p className="ja-prose-muted">
              {l(
                'Based on historical advertising cadence, recent contract awards, and career-board activity. Not a confirmed hiring plan.',
                'Baserat på historisk annonseringsfrekvens, nya kontrakt och karriärsideaktivitet. Inte en bekräftad rekryteringsplan.',
              )}
            </p>
            {sig.reasons && sig.reasons.length > 0 && (
              <ul className="ja-bullet-list">
                {sig.reasons.map((r) => (
                  <li key={r}>{r}</li>
                ))}
              </ul>
            )}
          </section>
          {openAds.length > 0 && (
            <section className="ja-section">
              <h3>
                {l(
                  `Open Data/IT roles (${openAds.length})`,
                  `Öppna Data/IT-roller (${openAds.length})`,
                )}
              </h3>
              <ul className="jb-brick-wall">
                {openAds.slice(0, 6).map((r) => (
                  <li key={r.ad.id}>
                    <BrickCard
                      tone={
                        r.facts?.experience_level === 'junior'
                          ? 'junior'
                          : r.facts?.experience_level === 'senior'
                            ? 'senior'
                            : 'mid'
                      }
                      title={r.ad.headline}
                      subtitle={[
                        r.ad.municipality,
                        r.ad.published?.slice(0, 10),
                      ]
                        .filter(Boolean)
                        .join(' · ')}
                      tags={(r.features ?? []).slice(0, 3)}
                      onClick={() => onOpenAd(r.ad.id)}
                    />
                  </li>
                ))}
              </ul>
            </section>
          )}
        </div>
        <div className="ja-detail-rail">
          <aside className="ja-facts">
            <dl>
              <div>
                <dt className="ja-label">
                  {l('Open roles now', 'Öppna roller nu')}
                </dt>
                <dd>{sig.open}</dd>
              </div>
              {emp && (
                <div>
                  <dt className="ja-label">
                    {l(
                      'Historical IT ads (12m)',
                      'Historiska IT-annonser (12 mån)',
                    )}
                  </dt>
                  <dd>{emp.ads}</dd>
                </div>
              )}
            </dl>
            <div className="ja-actions">
              <button
                type="button"
                className="btn"
                onClick={() => onEmployer(orgId)}
              >
                {l('View employer →', 'Visa arbetsgivare →')}
              </button>
              <button
                type="button"
                className="btn-quiet"
                onClick={() => onExploreJobs(orgId)}
              >
                {l('Related jobs →', 'Relaterade jobb →')}
              </button>
            </div>
          </aside>
        </div>
      </article>
    )
  }

  return (
    <article className="ja-detail ja-upcoming-detail">
      <button type="button" className="btn-text ja-back" onClick={onBack}>
        ← {backLabel ?? l('Back to Upcoming', 'Tillbaka till Kommande')}
      </button>
      <p className="ja-empty">
        {l('Item not found.', 'Objektet hittades inte.')}
      </p>
    </article>
  )
}
