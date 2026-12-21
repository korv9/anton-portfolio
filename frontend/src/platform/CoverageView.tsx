import { useState } from 'react'
import { l } from '../i18n'
import {
  fmt,
  useFile,
  type Catalog,
  type Intelligence,
  type Navigate,
} from './model'
import { Badge, Facts, Inspect, Missing, Select } from './parts'

const TABS = [
  'sources',
  'employers',
  'contracts',
  'ats',
  'discovery',
  'annual_reports',
  'reconciliation',
] as const
type Tab = (typeof TABS)[number]

const PAGE_SIZE = 25

function sourceRoute(name: string) {
  return name === 'platsbanken'
    ? 'job_assistant'
    : name === 'ats'
      ? 'job_ats'
      : name === 'jsearch'
        ? 'job_jsearch'
        : name
}

function Pager({
  page,
  total,
  onPage,
}: {
  page: number
  total: number
  onPage: (p: number) => void
}) {
  const pages = Math.max(1, Math.ceil(total / PAGE_SIZE))
  if (pages <= 1) return null
  return (
    <div className="dp-tools">
      <button disabled={page <= 0} onClick={() => onPage(page - 1)}>
        ← {l('Prev', 'Föregående')}
      </button>
      <span>
        {page + 1} / {pages} ({fmt(total)})
      </span>
      <button disabled={page + 1 >= pages} onClick={() => onPage(page + 1)}>
        {l('Next', 'Nästa')} →
      </button>
    </div>
  )
}

export function CoverageView({
  cat,
  go,
  params,
  intelligenceUrl,
}: {
  cat?: Catalog | null
  go: Navigate
  params: URLSearchParams
  intelligenceUrl?: string
}) {
  const c = cat?.coverage
  const rawTab = params.get('tab') || 'sources'
  const tab: Tab = (TABS as readonly string[]).includes(rawTab)
    ? (rawTab as Tab)
    : 'sources'

  const intel = useFile<Intelligence>(
    intelligenceUrl ?? '',
    (d) => d.schema === 1 && !!d.reconciliation && !!d.employer_coverage,
  )

  const [windowKey, setWindowKey] = useState('30d')
  const [empQ, setEmpQ] = useState('')
  const [empSector, setEmpSector] = useState('')
  const [empMissing, setEmpMissing] = useState('')
  const [empPage, setEmpPage] = useState(0)
  const [empOpen, setEmpOpen] = useState<
    Intelligence['employer_coverage']['opportunities'][number] | null
  >(null)

  const [atsQ, setAtsQ] = useState('')
  const [atsSys, setAtsSys] = useState('')
  const [atsCat, setAtsCat] = useState(() => params.get('atsCat') || '')
  const [atsComp, setAtsComp] = useState(() => params.get('atsComp') || '')
  const [atsPage, setAtsPage] = useState(0)
  const [growthWin, setGrowthWin] = useState('latest_comparable')
  const [atsOpen, setAtsOpen] = useState<
    Intelligence['ats_health']['boards'][number] | null
  >(null)

  const [discQ, setDiscQ] = useState('')
  const [discStep, setDiscStep] = useState('')
  const [discState, setDiscState] = useState('')
  const [discPage, setDiscPage] = useState(0)
  const [discOpen, setDiscOpen] = useState<
    NonNullable<Intelligence['discovery']>['employers'][number] | null
  >(null)

  if (!c) {
    return (
      <>
        <h1>{l('Coverage', 'Täckning')}</h1>
        <Missing loading={cat === undefined} />
      </>
    )
  }

  const pb = c.sources.find((s) => s.name === 'platsbanken')
  const pbJobs = pb?.jobs ?? 0
  const externalOnly = Math.max(0, c.open_jobs - pbJobs)
  const externalPct =
    c.open_jobs > 0 ? ((100 * externalOnly) / c.open_jobs).toFixed(1) : '0.0'
  const ats = c.ats
  const failRate =
    ats.monitored > 0 ? ((100 * ats.failed) / ats.monitored).toFixed(1) : '0.0'

  const tabLabels: Record<Tab, string> = {
    sources: l('Sources', 'Källor'),
    employers: l('Employers', 'Arbetsgivare'),
    contracts: l('Contracts', 'Kontrakt'),
    ats: 'ATS',
    discovery: l('Discovery', 'Upptäckt'),
    annual_reports: l('Annual reports', 'Årsredovisningar'),
    reconciliation: l('Reconciliation', 'Avstämning'),
  }

  const empOpps = (intel?.employer_coverage.opportunities ?? []).filter((o) => {
    if (empSector && o.sector !== empSector) return false
    if (empMissing && !o.missing.includes(empMissing)) return false
    if (empQ) {
      const q = empQ.toLowerCase()
      return (
        (o.name || '').toLowerCase().includes(q) ||
        o.org_number.includes(q) ||
        (o.hq_city || '').toLowerCase().includes(q) ||
        (o.sni_text || '').toLowerCase().includes(q)
      )
    }
    return true
  })

  const atsBoards = (intel?.ats_health.boards ?? []).filter((b) => {
    if (atsSys && b.system !== atsSys) return false
    if (atsCat && b.category !== atsCat) return false
    if (atsComp && (b.completeness || 'unknown') !== atsComp) return false
    if (atsQ) {
      const q = atsQ.toLowerCase()
      return (
        b.board.toLowerCase().includes(q) ||
        (b.employer || '').toLowerCase().includes(q) ||
        (b.org_number || '').includes(q)
      )
    }
    return true
  })

  const winRows = intel?.source_intelligence.windows[windowKey] ?? []

  return (
    <>
      <h1>{l('Coverage', 'Täckning')}</h1>
      <div className="dp-tabs" role="tablist">
        {TABS.map((t) => (
          <button
            key={t}
            type="button"
            aria-pressed={tab === t}
            onClick={() => go({ tab: t === 'sources' ? '' : t })}
          >
            {tabLabels[t]}
          </button>
        ))}
      </div>

      {tab === 'sources' && (
        <>
          <p>
            {l(
              'Active open Data/IT canonical jobs in the current published warehouse, by contributing source, pairwise overlap, and marginal loss.',
              'Aktiva öppna kanoniska Data/IT-jobb i nuvarande publicerade datalager, per bidragande källa, parvis överlapp och marginalbortfall.',
            )}
          </p>

          <h2>{l('Market coverage summary', 'Sammanfattning av täckning')}</h2>
          <Facts
            items={{
              [l(
                'Active canonical Data/IT jobs',
                'Aktiva kanoniska Data/IT-jobb',
              )]: c.open_jobs,
              [l('With Platsbanken reference', 'Med Platsbanken-referens')]:
                pbJobs,
              [l(
                'Exclusive outside Platsbanken',
                'Exklusivt utanför Platsbanken',
              )]: `${fmt(externalOnly)} (${externalPct}%)`,
              [l('Identified employers', 'Identifierade arbetsgivare')]:
                c.employers,
              [l('Contributing sources', 'Bidragande källor')]:
                c.sources.length,
            }}
          />

          <h2>
            {l(
              'Source contribution & marginal loss',
              'Källbidrag och marginalbortfall',
            )}
          </h2>
          <div className="dp-scroll">
            <table>
              <thead>
                <tr>
                  <th>{l('Source', 'Källa')}</th>
                  <th>{l('Active jobs', 'Aktiva jobb')}</th>
                  <th>{l('Exclusive (loss if removed)', 'Exklusiva')}</th>
                  <th>{l('Overlap', 'Överlapp')}</th>
                  <th>{l('Exclusive share', 'Exklusiv andel')}</th>
                  <th>{l('Employers', 'Arbetsgivare')}</th>
                </tr>
              </thead>
              <tbody>
                {c.sources.map((s) => {
                  const share =
                    s.jobs > 0
                      ? ((100 * s.exclusive) / s.jobs).toFixed(1)
                      : '0.0'
                  return (
                    <tr key={s.name}>
                      <td>
                        <button
                          onClick={() =>
                            go({
                              view: 'sources',
                              source: sourceRoute(s.name),
                            })
                          }
                        >
                          {s.name} →
                        </button>
                      </td>
                      <td>{fmt(s.jobs)}</td>
                      <td>{fmt(s.exclusive)}</td>
                      <td>{fmt(s.overlap)}</td>
                      <td>{share}%</td>
                      <td>{fmt(s.employers)}</td>
                    </tr>
                  )
                })}
              </tbody>
            </table>
          </div>

          {intel && (
            <>
              <h2>
                {l(
                  'Pairwise source overlap (active Data/IT)',
                  'Parvis källöverlapp (aktiva Data/IT)',
                )}
              </h2>
              <div className="dp-scroll">
                <table>
                  <thead>
                    <tr>
                      <th>{l('Source A', 'Källa A')}</th>
                      <th>{l('Source B', 'Källa B')}</th>
                      <th>{l('Shared canonical jobs', 'Delade jobb')}</th>
                      <th>{l('% of Source A', '% av källa A')}</th>
                    </tr>
                  </thead>
                  <tbody>
                    {intel.source_intelligence.overlap_matrix
                      .filter((p) => p.source_a !== p.source_b)
                      .map((p) => (
                        <tr key={`${p.source_a}:${p.source_b}`}>
                          <td>{p.source_a}</td>
                          <td>{p.source_b}</td>
                          <td>{fmt(p.shared_jobs)}</td>
                          <td>{(p.pct_of_a * 100).toFixed(1)}%</td>
                        </tr>
                      ))}
                  </tbody>
                </table>
              </div>

              <h2>
                {l(
                  'First-discovery & latency by window',
                  'Första upptäckt och latens per tidsfönster',
                )}
              </h2>
              <div className="dp-tools">
                <Select
                  title={l('Window', 'Tidsfönster')}
                  options={Object.keys(intel.source_intelligence.windows)}
                  value={windowKey}
                  change={(v) => {
                    if (v) setWindowKey(v)
                  }}
                />
              </div>
              {winRows.length > 0 ? (
                <div className="dp-scroll">
                  <table>
                    <thead>
                      <tr>
                        <th>{l('Source', 'Källa')}</th>
                        <th>{l('Listings', 'Annonser')}</th>
                        <th>{l('Canonical', 'Kanoniska')}</th>
                        <th>{l('First-finder share', 'Först-hittad')}</th>
                        <th>{l('Median latency (h)', 'Medianlatens (h)')}</th>
                        <th>{l('Run success', 'Körningsgrad')}</th>
                      </tr>
                    </thead>
                    <tbody>
                      {winRows.map((w) => (
                        <tr key={w.source}>
                          <td>{w.source}</td>
                          <td>{fmt(w.total_listings)}</td>
                          <td>{fmt(w.unique_canonical_jobs)}</td>
                          <td>
                            {w.first_finder_share != null
                              ? `${(w.first_finder_share * 100).toFixed(1)}%`
                              : '—'}
                          </td>
                          <td>
                            {w.median_latency_hours != null
                              ? w.median_latency_hours
                              : '—'}
                          </td>
                          <td>
                            {w.run_success_rate != null
                              ? `${(w.run_success_rate * 100).toFixed(1)}%`
                              : '—'}
                          </td>
                        </tr>
                      ))}
                    </tbody>
                  </table>
                </div>
              ) : (
                <Missing />
              )}

              <h2>{l('Source role inventory', 'Källroller i plattformen')}</h2>
              <div className="dp-scroll">
                <table>
                  <thead>
                    <tr>
                      <th>{l('Source', 'Källa')}</th>
                      <th>{l('Role', 'Roll')}</th>
                    </tr>
                  </thead>
                  <tbody>
                    {intel.source_intelligence.catalog.map((s) => (
                      <tr key={s.id}>
                        <td>{s.name}</td>
                        <td>
                          <code>{s.kind}</code>
                        </td>
                      </tr>
                    ))}
                  </tbody>
                </table>
              </div>

              {intel.historical_coverage &&
                intel.historical_coverage.sources.length > 0 && (
                  <>
                    <h2>
                      {l(
                        'Historical coverage & ML-readiness',
                        'Historisk täckning & ML-beredskap',
                      )}
                    </h2>
                    <div className="dp-scroll">
                      <table>
                        <thead>
                          <tr>
                            <th>{l('Source', 'Källa')}</th>
                            <th>{l('Window', 'Period')}</th>
                            <th>{l('Cadence', 'Kadens')}</th>
                            <th>{l('Point-in-time key', 'Tidpunkt')}</th>
                            <th>{l('ML-readiness note', 'ML-beredskap')}</th>
                          </tr>
                        </thead>
                        <tbody>
                          {intel.historical_coverage.sources.map((s) => (
                            <tr key={s.source}>
                              <td>
                                <code>{s.source}</code>
                              </td>
                              <td>
                                {s.start_date ?? '—'} → {s.end_date ?? '—'}
                              </td>
                              <td>{s.cadence ?? '—'}</td>
                              <td>
                                <small>{s.point_in_time}</small>
                              </td>
                              <td>
                                <small>{s.ml_readiness_note}</small>
                              </td>
                            </tr>
                          ))}
                        </tbody>
                      </table>
                    </div>
                  </>
                )}
            </>
          )}

          <h2>{l('ATS career-board funnel', 'Karriärsidor (ATS-tratt)')}</h2>
          {ats.monitored > 0 ? (
            <>
              <Facts
                items={{
                  [l('Monitored boards', 'Bevakade sidor')]: ats.monitored,
                  [l('Verified OK', 'Verifierade OK')]: ats.verified,
                  [l('Active with open jobs', 'Aktiva med öppna jobb')]:
                    ats.active,
                  [l('Valid empty boards', 'Giltigt tomma sidor')]: ats.empty,
                  [l('Failed boards', 'Felande sidor')]:
                    `${fmt(ats.failed)} (${failRate}%)`,
                }}
              />
              <p>
                <Badge
                  value={
                    ats.failed === 0
                      ? 'success'
                      : ats.failed / ats.monitored <= 0.1
                        ? 'partial'
                        : 'degraded'
                  }
                />{' '}
                <button onClick={() => go({ tab: 'ats' })}>
                  {l('Inspect ATS board health', 'Granska ATS-hälsa')} →
                </button>{' '}
                <button
                  onClick={() => go({ view: 'sources', source: 'job_ats' })}
                >
                  {l('Inspect ATS source status', 'Granska ATS-källstatus')} →
                </button>
              </p>
            </>
          ) : (
            <Missing />
          )}
        </>
      )}

      {tab === 'employers' &&
        (intel ? (
          <>
            <h2>
              {l(
                'Employer enrichment coverage (eligibility-aware)',
                'Arbetsgivartäckning (behörighetsmedveten)',
              )}
            </h2>
            <Facts
              items={{
                [l('Registered organisations', 'Registrerade organisationer')]:
                  intel.employer_coverage.summary.total_registered,
                [l(
                  'Legal entities with org.nr',
                  'Juridiska enheter med org.nr',
                )]: intel.employer_coverage.summary.verified_org_number,
                [l('Name-only unresolved', 'Namnbaserade utan org.nr')]:
                  intel.employer_coverage.summary.unresolved_name_only,
                [l('SCB matched', 'SCB-matchade')]:
                  intel.employer_coverage.summary.with_scb,
                [l('With SNI code', 'Med SNI-kod')]:
                  intel.employer_coverage.summary.with_sni,
                [l('Verified domains', 'Verifierade domäner')]:
                  intel.employer_coverage.summary.with_domain,
                [l(
                  'Employers with monitored ATS',
                  'Arbetsgivare med bevakad ATS',
                )]: intel.employer_coverage.summary.with_ats_board,
                [l('Active hiring employers', 'Aktivt rekryterande')]:
                  intel.employer_coverage.summary.with_active_jobs,
                [l('Corporate eligible (AB)', 'Aktiebolag (årsredovisning)')]:
                  intel.employer_coverage.summary.corporate_eligible,
                [l('Corporate annual reports', 'Bolag med årsredovisning')]:
                  intel.employer_coverage.summary.corporate_annual_report_pct !=
                  null
                    ? `${fmt(intel.employer_coverage.summary.with_annual_reports)} (${intel.employer_coverage.summary.corporate_annual_report_pct}%)`
                    : intel.employer_coverage.summary.with_annual_reports,
                [l(
                  'Public sector (exempt from corporate AR)',
                  'Offentlig sektor',
                )]: intel.employer_coverage.summary.public_sector,
                [l('With TED contracts', 'Med TED-upphandlingar')]:
                  intel.employer_coverage.summary.with_ted_contracts,
              }}
            />

            {intel.employer_coverage.brick_availability && (
              <>
                <h2>
                  {l(
                    'Employer Brick & identity coverage by source',
                    'Arbetsgivarbricka & identitetstäckning per källa',
                  )}
                </h2>
                <Facts
                  items={{
                    [l(
                      'Open canonical Data/IT jobs',
                      'Öppna kanoniska Data/IT-jobb',
                    )]: intel.employer_coverage.brick_availability.open_jobs,
                    [l('With valid Swedish org.nr', 'Med giltigt org.nr')]:
                      intel.employer_coverage.brick_availability
                        .with_org_number,
                    [l('With Employer Brick', 'Med Arbetsgivarbricka')]:
                      `${fmt(intel.employer_coverage.brick_availability.with_employer_brick)} (${intel.employer_coverage.brick_availability.coverage_pct ?? 0}%)`,
                    [l('Missing Employer Brick', 'Saknar Arbetsgivarbricka')]:
                      Math.max(
                        0,
                        intel.employer_coverage.brick_availability.open_jobs -
                          intel.employer_coverage.brick_availability
                            .with_employer_brick,
                      ),
                  }}
                />
                <div className="dp-scroll">
                  <table>
                    <thead>
                      <tr>
                        <th>{l('Source', 'Källa')}</th>
                        <th>{l('Open IT jobs', 'Öppna IT-jobb')}</th>
                        <th>{l('Valid org.nr', 'Giltigt org.nr')}</th>
                        <th>{l('Employer Brick', 'Arbetsgivarbricka')}</th>
                        <th>{l('Unresolved', 'Olösta')}</th>
                        <th>{l('Coverage', 'Täckning')}</th>
                      </tr>
                    </thead>
                    <tbody>
                      {intel.employer_coverage.brick_availability.by_source.map(
                        (s) => (
                          <tr key={s.source}>
                            <td>
                              <code>{s.source}</code>
                            </td>
                            <td>{fmt(s.open_jobs)}</td>
                            <td>{fmt(s.with_org_number)}</td>
                            <td>{fmt(s.with_employer_brick)}</td>
                            <td>
                              {fmt(
                                Math.max(
                                  0,
                                  s.open_jobs - s.with_employer_brick,
                                ),
                              )}
                            </td>
                            <td>
                              {s.coverage_pct != null
                                ? `${s.coverage_pct}%`
                                : '—'}
                            </td>
                          </tr>
                        ),
                      )}
                    </tbody>
                  </table>
                </div>
              </>
            )}

            {intel.employer_coverage.classification_quality && (
              <>
                <h2>
                  {l(
                    'Company classification quality (SNI 2025 & observed capabilities)',
                    'Företagsklassificeringskvalitet (SNI 2025 & observerade kompetenser)',
                  )}
                </h2>
                <Facts
                  items={{
                    [l(
                      'Business model classified',
                      'Affärsmodell klassificerad',
                    )]:
                      `${fmt(intel.employer_coverage.classification_quality.business_model_classified)} (${intel.employer_coverage.classification_quality.business_model_pct ?? 0}%)`,
                    [l('SNI 2025 industry classified', 'SNI 2025-bransch')]:
                      `${fmt(intel.employer_coverage.classification_quality.industry_classified)} (${intel.employer_coverage.classification_quality.industry_pct ?? 0}%)`,
                    [l('Workforce size known', 'Företagsstorlek känd')]:
                      `${fmt(intel.employer_coverage.classification_quality.size_band_classified)} (${intel.employer_coverage.classification_quality.size_band_pct ?? 0}%)`,
                    [l(
                      'Observed hiring capabilities',
                      'Observerade kompetensområden',
                    )]:
                      `${fmt(intel.employer_coverage.classification_quality.capabilities_observed)} (${intel.employer_coverage.classification_quality.capabilities_pct ?? 0}%)`,
                  }}
                />
                <div className="dp-scroll">
                  <table>
                    <thead>
                      <tr>
                        <th>{l('Business model', 'Affärsmodell')}</th>
                        <th>{l('Employers', 'Arbetsgivare')}</th>
                        <th>{l('Share', 'Andel')}</th>
                      </tr>
                    </thead>
                    <tbody>
                      {Object.entries(
                        intel.employer_coverage.classification_quality
                          .by_business_model,
                      ).map(([k, v]) => {
                        const tot =
                          intel.employer_coverage.classification_quality
                            ?.total_employers || 1
                        return (
                          <tr key={k}>
                            <td>
                              <code>{k}</code>
                            </td>
                            <td>{fmt(v)}</td>
                            <td>{((100 * v) / tot).toFixed(1)}%</td>
                          </tr>
                        )
                      })}
                    </tbody>
                  </table>
                </div>
              </>
            )}

            {intel.employer_coverage.identity_review_queue &&
              intel.employer_coverage.identity_review_queue.length > 0 && (
                <>
                  <h2>
                    {l(
                      'Employer identity review queue (read-only)',
                      'Granskningskö för arbetsgivaridentitet (skrivskyddad)',
                    )}
                  </h2>
                  <p>
                    {l(
                      'Unresolved open-job employers ranked by active vacancy impact. Confirm or reject via platform/seeds/employer_overrides.csv.',
                      'Olösta arbetsgivare med öppna annonser rankade efter påverkan. Bekräfta eller avvisa via platform/seeds/employer_overrides.csv.',
                    )}
                  </p>
                  <div className="dp-scroll">
                    <table>
                      <thead>
                        <tr>
                          <th>{l('Employer name', 'Arbetsgivarnamn')}</th>
                          <th>{l('Source', 'Källa')}</th>
                          <th>{l('Open IT jobs', 'Öppna IT-jobb')}</th>
                          <th>{l('Reason', 'Orsak')}</th>
                          <th>{l('Suggested action', 'Föreslagen åtgärd')}</th>
                          <th>{l('Sample', 'Exempel')}</th>
                        </tr>
                      </thead>
                      <tbody>
                        {intel.employer_coverage.identity_review_queue
                          .slice(0, 25)
                          .map((q) => (
                            <tr key={`${q.source}-${q.employer_name}`}>
                              <td>{q.employer_name}</td>
                              <td>
                                <code>{q.source}</code>
                              </td>
                              <td>{fmt(q.open_jobs)}</td>
                              <td>
                                <code>{q.reason}</code>
                              </td>
                              <td>{q.suggested_action}</td>
                              <td>
                                {q.sample_job_id ? (
                                  <button
                                    type="button"
                                    onClick={() =>
                                      go({
                                        view: 'inspect',
                                        id: q.sample_job_id!,
                                      })
                                    }
                                  >
                                    <code>{q.sample_job_id}</code> →
                                  </button>
                                ) : (
                                  '—'
                                )}
                              </td>
                            </tr>
                          ))}
                      </tbody>
                    </table>
                  </div>
                </>
              )}

            {intel.employer_coverage.identity_quality && (
              <>
                <h2>
                  {l(
                    'Employer identity quality & ATS linkage',
                    'Arbetsgivaridentitet & ATS-koppling',
                  )}
                </h2>
                <Facts
                  items={{
                    [l('Luhn-valid Swedish org.nr', 'Luhn-giltiga org.nr')]:
                      intel.employer_coverage.identity_quality
                        .luhn_valid_org_number,
                    [l('Malformed org.nr', 'Ogiltiga org.nr')]:
                      intel.employer_coverage.identity_quality
                        .malformed_org_number,
                    [l('ATS boards linked to org.nr', 'ATS-sidor kopplade')]:
                      intel.employer_coverage.identity_quality
                        .ats_link_rate_pct != null
                        ? `${fmt(intel.employer_coverage.identity_quality.ats_boards_linked)} / ${fmt(intel.employer_coverage.identity_quality.ats_boards_total)} (${intel.employer_coverage.identity_quality.ats_link_rate_pct}%)`
                        : intel.employer_coverage.identity_quality
                            .ats_boards_linked,
                    [l('Unlinked ATS boards', 'Okopplade ATS-sidor')]:
                      intel.employer_coverage.identity_quality
                        .ats_boards_unlinked,
                    [l('Active identity overrides', 'Aktiva manuella regler')]:
                      intel.employer_coverage.identity_quality.active_overrides,
                    ...Object.fromEntries(
                      Object.entries(
                        intel.employer_coverage.identity_quality
                          .ats_unlinked_outcomes,
                      ).map(([k, v]) => [
                        `${l('Unlinked', 'Okopplade')}: ${k}`,
                        v,
                      ]),
                    ),
                  }}
                />
              </>
            )}

            {intel.employer_coverage.cross_domain_matrix && (
              <>
                <h2>
                  {l(
                    'Cross-domain employer coverage matrix (mutually exclusive)',
                    'Tvärdomäntäckning per arbetsgivare (ömsesidigt uteslutande)',
                  )}
                </h2>
                <Facts
                  items={{
                    [l('Resolved legal entities', 'Juridiska enheter')]:
                      intel.employer_coverage.cross_domain_matrix
                        .resolved_total,
                    [l('Unresolved name-only', 'Namnbaserade utan org.nr')]:
                      intel.employer_coverage.cross_domain_matrix
                        .unresolved_name_only,
                    ...Object.fromEntries(
                      intel.employer_coverage.cross_domain_matrix.intersections.map(
                        (i) => [
                          i.label,
                          i.pct_of_resolved != null
                            ? `${fmt(i.count)} (${i.pct_of_resolved}%)`
                            : fmt(i.count),
                        ],
                      ),
                    ),
                  }}
                />
                <div className="dp-scroll">
                  <table>
                    <thead>
                      <tr>
                        <th>{l('Combination', 'Kombination')}</th>
                        <th>{l('Jobs', 'Jobb')}</th>
                        <th>{l('Financials', 'Ekonomi')}</th>
                        <th>{l('Contracts', 'Kontrakt')}</th>
                        <th>{l('Employers', 'Bolag')}</th>
                        <th>{l('% of resolved', '% av juridiska')}</th>
                      </tr>
                    </thead>
                    <tbody>
                      {intel.employer_coverage.cross_domain_matrix.buckets.map(
                        (b) => (
                          <tr key={b.id}>
                            <td>{b.label}</td>
                            <td>{b.has_jobs ? '✓' : '—'}</td>
                            <td>{b.has_financials ? '✓' : '—'}</td>
                            <td>{b.has_contracts ? '✓' : '—'}</td>
                            <td>{fmt(b.count)}</td>
                            <td>
                              {b.pct_of_resolved != null
                                ? `${b.pct_of_resolved}%`
                                : '—'}
                            </td>
                          </tr>
                        ),
                      )}
                    </tbody>
                  </table>
                </div>
              </>
            )}

            <h2>{l('Coverage by sector', 'Täckning per sektor')}</h2>
            <div className="dp-scroll">
              <table>
                <thead>
                  <tr>
                    <th>{l('Sector', 'Sektor')}</th>
                    <th>{l('Total', 'Totalt')}</th>
                    <th>{l('Domain', 'Domän')}</th>
                    <th>ATS</th>
                    <th>{l('Active jobs', 'Aktiva jobb')}</th>
                    <th>{l('Annual report', 'Årsredovisning')}</th>
                    <th>TED</th>
                  </tr>
                </thead>
                <tbody>
                  {intel.employer_coverage.by_sector.map((s) => (
                    <tr key={s.sector}>
                      <td>{s.sector}</td>
                      <td>{fmt(s.total)}</td>
                      <td>{fmt(s.with_domain)}</td>
                      <td>{fmt(s.with_ats)}</td>
                      <td>{fmt(s.with_active_jobs)}</td>
                      <td>{fmt(s.with_annual_reports)}</td>
                      <td>{fmt(s.with_ted)}</td>
                    </tr>
                  ))}
                </tbody>
              </table>
            </div>

            <h2>
              {l(
                'Top actionable employers missing domain or ATS',
                'Prioriterade arbetsgivare utan domän eller ATS',
              )}
            </h2>
            <div className="dp-tools">
              <input
                type="search"
                placeholder={l(
                  'Search employer, org.nr, city, SNI…',
                  'Sök arbetsgivare, org.nr, stad, SNI…',
                )}
                value={empQ}
                onChange={(e) => {
                  setEmpQ(e.target.value)
                  setEmpPage(0)
                }}
              />
              <Select
                title={l('All sectors', 'Alla sektorer')}
                options={intel.employer_coverage.by_sector.map((s) => s.sector)}
                value={empSector}
                change={(v) => {
                  setEmpSector(v)
                  setEmpPage(0)
                }}
              />
              <Select
                title={l('Any missing field', 'Alla saknade fält')}
                options={['domain', 'ats', 'annual_report']}
                value={empMissing}
                change={(v) => {
                  setEmpMissing(v)
                  setEmpPage(0)
                }}
              />
            </div>
            <div className="dp-scroll">
              <table>
                <thead>
                  <tr>
                    <th>{l('Employer', 'Arbetsgivare')}</th>
                    <th>{l('Sector', 'Sektor')}</th>
                    <th>{l('City', 'Stad')}</th>
                    <th>{l('Open ads', 'Öppna')}</th>
                    <th>{l('History', 'Historik')}</th>
                    <th>TED</th>
                    <th>{l('Missing', 'Saknas')}</th>
                  </tr>
                </thead>
                <tbody>
                  {empOpps
                    .slice(empPage * PAGE_SIZE, (empPage + 1) * PAGE_SIZE)
                    .map((o) => (
                      <tr key={o.org_number} onClick={() => setEmpOpen(o)}>
                        <td>
                          <button>{o.name ?? o.org_number}</button>
                        </td>
                        <td>{o.sector}</td>
                        <td>{o.hq_city ?? '—'}</td>
                        <td>{fmt(o.open_ads)}</td>
                        <td>{fmt(o.historical_ads)}</td>
                        <td>{fmt(o.ted_awards)}</td>
                        <td>{o.missing.join(', ')}</td>
                      </tr>
                    ))}
                </tbody>
              </table>
            </div>
            <Pager page={empPage} total={empOpps.length} onPage={setEmpPage} />
            {empOpen && (
              <Inspect
                title={empOpen.name ?? empOpen.org_number}
                close={() => setEmpOpen(null)}
              >
                <Facts
                  items={{
                    [l('Org.nr', 'Org.nr')]: empOpen.org_number,
                    [l('Sector', 'Sektor')]: empOpen.sector,
                    [l('SNI', 'SNI')]: empOpen.sni_text,
                    [l('HQ city', 'Säte')]: empOpen.hq_city,
                    [l('Open ads', 'Öppna annonser')]: empOpen.open_ads,
                    [l('Historical ads', 'Historiska annonser')]:
                      empOpen.historical_ads,
                    [l('TED awards', 'TED-tilldelningar')]: empOpen.ted_awards,
                    [l('Priority score', 'Prioritetspoäng')]:
                      empOpen.priority_score,
                    [l('Missing', 'Saknas')]: empOpen.missing.join(', '),
                  }}
                />
              </Inspect>
            )}
          </>
        ) : (
          <Missing loading={!!intelligenceUrl && intel === undefined} />
        ))}

      {tab === 'ats' &&
        (intel ? (
          <>
            <h2>{l('ATS failure root causes', 'ATS-hälsa & felorsaker')}</h2>
            <Facts items={intel.ats_health.categories} />

            {intel.ats_health.completeness && (
              <>
                <h3>{l('Source completeness', 'Källfullständighet')}</h3>
                <Facts items={intel.ats_health.completeness} />
              </>
            )}

            {intel.ats_health.grain_summary && (
              <details>
                <summary>
                  {l(
                    'Metric definitions · board count grains',
                    'Måttdefinitioner · antal karriärsidor',
                  )}
                </summary>
                <Facts
                  items={{
                    [l(
                      'Polled boards (latest day)',
                      'Avlästa sidor (senaste dag)',
                    )]: intel.ats_health.grain_summary.polled_boards,
                    [l(
                      'Verified boards (HTTP ok)',
                      'Verifierade sidor (HTTP ok)',
                    )]: intel.ats_health.grain_summary.verified_boards,
                    [l(
                      'Active boards (>0 positions)',
                      'Aktiva sidor (>0 tjänster)',
                    )]: intel.ats_health.grain_summary.active_boards,
                    [l(
                      'Valid empty boards (0 positions)',
                      'Giltiga tomma sidor (0 tjänster)',
                    )]: intel.ats_health.grain_summary.empty_boards,
                    [l(
                      'Boards with resolved org.nr',
                      'Sidor kopplade till org.nr',
                    )]: intel.ats_health.grain_summary.boards_with_org_number,
                    [l(
                      'Employers with current ATS board',
                      'Arbetsgivare med aktiv ATS-sida',
                    )]:
                      intel.ats_health.grain_summary
                        .employers_with_current_ats_board,
                  }}
                />
              </details>
            )}

            <h2>{l('By ATS provider', 'Per ATS-leverantör')}</h2>
            <div className="dp-scroll">
              <table>
                <thead>
                  <tr>
                    <th>{l('Provider', 'Leverantör')}</th>
                    <th>{l('Monitored', 'Bevakade')}</th>
                    <th>{l('Active', 'Aktiva')}</th>
                    <th>{l('Empty', 'Tomma')}</th>
                    <th>{l('Failed', 'Fel')}</th>
                    <th>{l('Positions', 'Tjänster')}</th>
                    <th>{l('Data/IT', 'Data/IT')}</th>
                    <th>{l('Exclusive', 'Exklusiva')}</th>
                  </tr>
                </thead>
                <tbody>
                  {intel.ats_health.providers.map((p) => (
                    <tr key={p.system}>
                      <td>{p.system}</td>
                      <td>{fmt(p.monitored)}</td>
                      <td>{fmt(p.active)}</td>
                      <td>{fmt(p.empty)}</td>
                      <td>{fmt(p.failed)}</td>
                      <td>{fmt(p.positions)}</td>
                      <td>{fmt(p.relevant_positions)}</td>
                      <td>{fmt(p.exclusive_jobs)}</td>
                    </tr>
                  ))}
                </tbody>
              </table>
            </div>

            <h2>{l('Monitored ATS boards', 'Bevakade ATS-sidor')}</h2>
            <div className="dp-tools">
              <input
                type="search"
                placeholder={l(
                  'Search board, employer, org.nr…',
                  'Sök board, arbetsgivare, org.nr…',
                )}
                value={atsQ}
                onChange={(e) => {
                  setAtsQ(e.target.value)
                  setAtsPage(0)
                }}
              />
              <Select
                title={l('All providers', 'Alla leverantörer')}
                options={intel.ats_health.providers.map((p) => p.system)}
                value={atsSys}
                change={(v) => {
                  setAtsSys(v)
                  setAtsPage(0)
                }}
              />
              <Select
                title={l('All categories', 'Alla kategorier')}
                options={Object.keys(intel.ats_health.categories)}
                value={atsCat}
                change={(v) => {
                  setAtsCat(v)
                  setAtsPage(0)
                }}
              />
              {intel.ats_health.completeness && (
                <Select
                  title={l('All completeness', 'All fullständighet')}
                  options={Object.keys(intel.ats_health.completeness)}
                  value={atsComp}
                  change={(v) => {
                    setAtsComp(v)
                    setAtsPage(0)
                  }}
                />
              )}
            </div>
            <div className="dp-scroll">
              <table>
                <thead>
                  <tr>
                    <th>{l('Board', 'Karriärsida')}</th>
                    <th>{l('Employer', 'Arbetsgivare')}</th>
                    <th>{l('Category', 'Kategori')}</th>
                    <th>{l('Completeness', 'Fullständighet')}</th>
                    <th>{l('Positions', 'Tjänster')}</th>
                    <th>{l('Exclusive', 'Exklusiva')}</th>
                    <th>{l('Failures', 'Fel i rad')}</th>
                  </tr>
                </thead>
                <tbody>
                  {atsBoards
                    .slice(atsPage * PAGE_SIZE, (atsPage + 1) * PAGE_SIZE)
                    .map((b) => (
                      <tr key={b.board} onClick={() => setAtsOpen(b)}>
                        <td>
                          <button>
                            <code>{b.board}</code>
                          </button>
                        </td>
                        <td>{b.employer ?? '—'}</td>
                        <td>
                          <Badge
                            value={
                              b.status === 'ok'
                                ? b.category === 'active'
                                  ? 'success'
                                  : 'cached'
                                : 'failed'
                            }
                          />{' '}
                          <small>{b.failure_category ?? b.category}</small>
                        </td>
                        <td>
                          <Badge value={b.completeness ?? 'unknown'} />
                        </td>
                        <td>
                          {fmt(b.positions)}
                          {b.status !== 'ok' &&
                            b.previous_valid_positions != null && (
                              <>
                                {' '}
                                <small>
                                  ({l('prev', 'tidigare')}{' '}
                                  {fmt(b.previous_valid_positions)})
                                </small>
                              </>
                            )}
                        </td>
                        <td>{fmt(b.exclusive_jobs)}</td>
                        <td>{fmt(b.consecutive_failures)}</td>
                      </tr>
                    ))}
                </tbody>
              </table>
            </div>
            <Pager
              page={atsPage}
              total={atsBoards.length}
              onPage={setAtsPage}
            />
            {atsOpen && (
              <Inspect title={atsOpen.board} close={() => setAtsOpen(null)}>
                <Facts
                  items={{
                    [l('Provider', 'Leverantör')]: atsOpen.system,
                    [l('Employer', 'Arbetsgivare')]: atsOpen.employer,
                    [l('Org.nr', 'Org.nr')]: atsOpen.org_number,
                    [l('Discovery sources', 'Upptäcktskällor')]:
                      atsOpen.sources.join(', '),
                    [l('Category', 'Kategori')]: atsOpen.category,
                    [l('Failure category', 'Felkategori')]:
                      atsOpen.failure_category,
                    [l('Completeness', 'Fullständighet')]:
                      atsOpen.completeness ?? 'unknown',
                    [l('Completeness evidence', 'Fullständighetsbevis')]:
                      atsOpen.completeness_evidence,
                    [l('Limitation reason', 'Begränsningsorsak')]:
                      atsOpen.limitation_reason,
                    [l('Recovery strategy', 'Återhämtningsstrategi')]:
                      atsOpen.recovery_strategy,
                    [l('Positions', 'Tjänster')]: atsOpen.positions,
                    [l(
                      'Previous valid positions',
                      'Tidigare giltiga tjänster',
                    )]: atsOpen.previous_valid_positions,
                    [l('Data/IT positions', 'Data/IT-tjänster')]:
                      atsOpen.relevant_positions,
                    [l('Exclusive jobs', 'Exklusiva jobb')]:
                      atsOpen.exclusive_jobs,
                    [l('Consecutive failures', 'Fel i rad')]:
                      atsOpen.consecutive_failures,
                    [l('Last HTTP status', 'Senaste HTTP-status')]:
                      atsOpen.last_error_status,
                    [l('Last complete poll', 'Senast lyckad')]:
                      atsOpen.last_complete_at,
                    [l('Last checked', 'Senast kontrollerad')]:
                      atsOpen.last_checked_at,
                  }}
                />
              </Inspect>
            )}
          </>
        ) : (
          <Missing loading={!!intelligenceUrl && intel === undefined} />
        ))}

      {tab === 'discovery' &&
        (intel ? (
          (() => {
            const disc = intel.discovery
            const discRows = disc?.employers ?? []
            const discQuery = discQ.trim().toLowerCase()
            const filteredDisc = discRows.filter((r) => {
              if (discStep && r.next_step !== discStep) return false
              if (discState && r.lifecycle_state !== discState) return false
              if (discQuery) {
                const hay = [
                  r.name,
                  r.org_number,
                  r.domain,
                  r.ats_board,
                  r.hq_city,
                ]
                  .filter(Boolean)
                  .join(' ')
                  .toLowerCase()
                if (!hay.includes(discQuery)) return false
              }
              return true
            })
            const discTotalPages = Math.max(
              1,
              Math.ceil(filteredDisc.length / PAGE_SIZE),
            )
            const discSafePage = Math.min(discPage, discTotalPages - 1)
            const discSlice = filteredDisc.slice(
              discSafePage * PAGE_SIZE,
              (discSafePage + 1) * PAGE_SIZE,
            )
            const discSteps = Array.from(
              new Set(discRows.map((r) => r.next_step)),
            ).sort()
            const discStates = Array.from(
              new Set(discRows.map((r) => r.lifecycle_state)),
            ).sort()
            return (
              <>
                {disc && disc.overview && (
                  <>
                    <h2>
                      {l(
                        'Autonomous employer discovery overview',
                        'Översikt för autonom arbetsgivarupptäckt',
                      )}
                    </h2>
                    <p>
                      {l(
                        'Offline evidence extraction runs before external HTTP or Tavily calls. Shared third-party ATS/agency portals are rejected from official company domains.',
                        'Offline-extraktion körs före externa HTTP- eller Tavily-anrop. Delade tredjepartsportaler avvisas från officiella företagsdomäner.',
                      )}
                    </p>
                    <Facts
                      items={{
                        [l('Inventory date', 'Inventeringsdatum')]: disc.day,
                        [l('Legal employers', 'Juridiska arbetsgivare')]:
                          disc.overview.total_employers,
                        [l('Official domains', 'Officiella domäner')]:
                          disc.overview.with_domain,
                        [l(
                          'High-confidence / verified domains',
                          'Verifierade / hög-konfidens-domäner',
                        )]: disc.overview.with_high_confidence_domain,
                        [l('ATS boards detected', 'Upptäckta ATS-sidor')]:
                          disc.overview.with_ats_detected,
                        [l('ATS boards active', 'Aktiva ATS-sidor')]:
                          disc.overview.with_ats_active,
                        [l(
                          'Ready for career-page probe',
                          'Redo för karriärsidesökning',
                        )]: disc.overview.ready_for_career_probe,
                        [l('Needs web discovery', 'Behöver webbsökning')]:
                          disc.overview.needs_web_discovery,
                        [l(
                          'Staffing / agencies dampened',
                          'Bemanningsbolag dämpade',
                        )]: disc.overview.intermediaries,
                        [l(
                          'Shared portals rejected',
                          'Delade portaler avvisade',
                        )]: disc.overview.shared_portals_rejected,
                      }}
                    />

                    {disc.funnel.length > 0 && (
                      <>
                        <h3>
                          {l(
                            'Employer-to-ATS conversion funnel',
                            'Konverteringstratt arbetsgivare till ATS',
                          )}
                        </h3>
                        <div className="dp-scroll">
                          <table>
                            <thead>
                              <tr>
                                <th>{l('Stage', 'Steg')}</th>
                                <th className="dp-num">
                                  {l('Employers', 'Arbetsgivare')}
                                </th>
                                <th className="dp-num">
                                  {l('Share', 'Andel')}
                                </th>
                              </tr>
                            </thead>
                            <tbody>
                              {disc.funnel.map((st) => (
                                <tr key={st.stage}>
                                  <td>{st.label}</td>
                                  <td className="dp-num">{fmt(st.count)}</td>
                                  <td className="dp-num">
                                    {st.pct != null ? `${st.pct}%` : '—'}
                                  </td>
                                </tr>
                              ))}
                            </tbody>
                          </table>
                        </div>
                      </>
                    )}

                    {disc.queue && (
                      <>
                        <h3>
                          {l(
                            'Discovery queue status & throughput',
                            'Status & genomströmning för upptäcktskön',
                          )}
                        </h3>
                        <Facts
                          items={{
                            [l('Eligible now', 'Redo att probas nu')]:
                              disc.queue.eligible_now,
                            [l('In cooldown', 'I viloperiod')]:
                              disc.queue.in_cooldown,
                            [l('Processed today', 'Bearbetade idag')]:
                              disc.queue.probed_today_total,
                            [l('Probed last run', 'Probad senaste körning')]:
                              disc.queue.orgs_probed_last_run,
                            [l(
                              'Boards found last run',
                              'Nya sidor senaste körning',
                            )]: disc.queue.boards_found_last_run,
                            [l(
                              'Last discovery run',
                              'Senaste upptäcktskörning',
                            )]: disc.queue.last_run_at,
                            [l(
                              'Est. runs remaining',
                              'Uppskattade körningar kvar',
                            )]: disc.queue.estimated_runs_remaining,
                          }}
                        />
                      </>
                    )}

                    {disc.methods.length > 0 && (
                      <>
                        <h3>
                          {l(
                            'Discovery method comparison',
                            'Jämförelse av upptäcktsmetoder',
                          )}
                        </h3>
                        <div className="dp-scroll">
                          <table>
                            <thead>
                              <tr>
                                <th>{l('Method', 'Metod')}</th>
                                <th className="dp-num">
                                  {l('Employers', 'Arbetsgivare')}
                                </th>
                                <th className="dp-num">
                                  {l('Verified boards', 'Verifierade sidor')}
                                </th>
                                <th className="dp-num">
                                  {l('Active', 'Aktiva')}
                                </th>
                                <th className="dp-num">
                                  {l('Raw jobs', 'Råa jobb')}
                                </th>
                                <th className="dp-num">
                                  {l('Data/IT', 'Data/IT')}
                                </th>
                                <th className="dp-num">
                                  {l('Exclusive', 'Exklusiva')}
                                </th>
                                <th className="dp-num">
                                  {l('Credits', 'Krediter')}
                                </th>
                              </tr>
                            </thead>
                            <tbody>
                              {disc.methods.map((m) => (
                                <tr key={m.method}>
                                  <td className="dp-mono">{m.method}</td>
                                  <td className="dp-num">{fmt(m.count)}</td>
                                  <td className="dp-num">
                                    {m.verified_boards != null
                                      ? fmt(m.verified_boards)
                                      : '—'}
                                  </td>
                                  <td className="dp-num">
                                    {m.active_boards != null
                                      ? fmt(m.active_boards)
                                      : '—'}
                                  </td>
                                  <td className="dp-num">
                                    {m.raw_positions != null
                                      ? fmt(m.raw_positions)
                                      : '—'}
                                  </td>
                                  <td className="dp-num">
                                    {m.open_it_jobs != null
                                      ? fmt(m.open_it_jobs)
                                      : '—'}
                                  </td>
                                  <td className="dp-num">
                                    {m.exclusive_open_it_jobs != null
                                      ? fmt(m.exclusive_open_it_jobs)
                                      : '—'}
                                  </td>
                                  <td className="dp-num">
                                    {m.credits_used != null
                                      ? fmt(m.credits_used)
                                      : '—'}
                                  </td>
                                </tr>
                              ))}
                            </tbody>
                          </table>
                        </div>
                        {disc.attribution_reconciliation && (
                          <Facts
                            items={{
                              [l(
                                'Monitored boards total',
                                'Bevakade sidor totalt',
                              )]:
                                disc.attribution_reconciliation
                                  .monitored_boards_total,
                              [l(
                                'Boards without org.nr (board-only grain)',
                                'Sidor utan org.nr (endast sidnivå)',
                              )]:
                                disc.attribution_reconciliation
                                  .boards_without_org_number_total,
                              [l('Live positions', 'Aktuella tjänster')]:
                                disc.attribution_reconciliation
                                  .live_positions_total,
                              [l(
                                'Carried-forward positions',
                                'Vidareförda tjänster',
                              )]:
                                disc.attribution_reconciliation
                                  .carried_forward_positions_total,
                              [l(
                                'Unexplained position delta',
                                'Oförklarad differens',
                              )]:
                                disc.attribution_reconciliation
                                  .unexplained_position_delta,
                            }}
                          />
                        )}
                      </>
                    )}

                    {disc.custom_career_pages &&
                      disc.custom_career_pages.supported_patterns.length >
                        0 && (
                        <>
                          <h3>
                            {l(
                              'Supported custom career-page extractors',
                              'Stödda egna karriärsideextraktorer',
                            )}
                          </h3>
                          <div className="dp-scroll">
                            <table>
                              <thead>
                                <tr>
                                  <th>{l('Pattern', 'Mönster')}</th>
                                  <th className="dp-num">
                                    {l('Pages', 'Sidor')}
                                  </th>
                                  <th className="dp-num">
                                    {l('Active', 'Aktiva')}
                                  </th>
                                  <th className="dp-num">
                                    {l('Positions', 'Tjänster')}
                                  </th>
                                  <th className="dp-num">
                                    {l('Data/IT', 'Data/IT')}
                                  </th>
                                  <th className="dp-num">
                                    {l('Exclusive', 'Exklusiva')}
                                  </th>
                                </tr>
                              </thead>
                              <tbody>
                                {disc.custom_career_pages.supported_patterns.map(
                                  (cp) => (
                                    <tr key={cp.pattern}>
                                      <td className="dp-mono">{cp.pattern}</td>
                                      <td className="dp-num">
                                        {fmt(cp.pages)}
                                      </td>
                                      <td className="dp-num">
                                        {fmt(cp.active_pages)}
                                      </td>
                                      <td className="dp-num">
                                        {fmt(cp.positions)}
                                      </td>
                                      <td className="dp-num">
                                        {fmt(cp.open_it_jobs)}
                                      </td>
                                      <td className="dp-num">
                                        {fmt(cp.exclusive_open_it_jobs)}
                                      </td>
                                    </tr>
                                  ),
                                )}
                              </tbody>
                            </table>
                          </div>
                        </>
                      )}

                    {disc.unsupported_patterns &&
                      Object.keys(disc.unsupported_patterns).length > 0 && (
                        <>
                          <h3>
                            {l(
                              'Unresolved career-page patterns',
                              'Ouppklarade karriärsidemönster',
                            )}
                          </h3>
                          <Facts items={disc.unsupported_patterns} />
                        </>
                      )}

                    {discRows.length > 0 && (
                      <>
                        <h3>
                          {l(
                            'Prioritized employer discovery queue (top 200)',
                            'Prioriterad upptäcktskö för arbetsgivare (topp 200)',
                          )}
                        </h3>
                        <div className="dp-tools">
                          <input
                            type="search"
                            value={discQ}
                            onChange={(e) => {
                              setDiscQ(e.target.value)
                              setDiscPage(0)
                            }}
                            placeholder={l(
                              'Search employer, org.nr, domain, board…',
                              'Sök arbetsgivare, org.nr, domän, board…',
                            )}
                            aria-label={l(
                              'Search discovery queue',
                              'Sök upptäcktskö',
                            )}
                          />
                          <Select
                            title={l('Next step', 'Nästa steg')}
                            value={discStep}
                            options={discSteps}
                            change={(v: string) => {
                              setDiscStep(v)
                              setDiscPage(0)
                            }}
                          />
                          <Select
                            title={l('State', 'Status')}
                            value={discState}
                            options={discStates}
                            change={(v: string) => {
                              setDiscState(v)
                              setDiscPage(0)
                            }}
                          />
                        </div>
                        <div className="dp-scroll">
                          <table>
                            <thead>
                              <tr>
                                <th>{l('Employer', 'Arbetsgivare')}</th>
                                <th>{l('Domain', 'Domän')}</th>
                                <th>{l('Confidence', 'Konfidens')}</th>
                                <th>{l('State', 'Status')}</th>
                                <th>{l('Next step', 'Nästa steg')}</th>
                                <th className="dp-num">
                                  {l('Priority', 'Prioritet')}
                                </th>
                              </tr>
                            </thead>
                            <tbody>
                              {discSlice.map((r) => (
                                <tr
                                  key={r.org_number}
                                  className="dp-click"
                                  onClick={() => setDiscOpen(r)}
                                >
                                  <td>
                                    {r.name ?? r.org_number}
                                    {r.is_intermediary ? ' · agency' : ''}
                                  </td>
                                  <td className="dp-mono">{r.domain ?? '—'}</td>
                                  <td>{r.domain_confidence ?? '—'}</td>
                                  <td>{r.lifecycle_state}</td>
                                  <td className="dp-mono">{r.next_step}</td>
                                  <td className="dp-num">
                                    {r.priority_score} ({r.priority_tier})
                                  </td>
                                </tr>
                              ))}
                            </tbody>
                          </table>
                        </div>
                        <Pager
                          page={discSafePage}
                          total={filteredDisc.length}
                          onPage={setDiscPage}
                        />
                        {discOpen && (
                          <Inspect
                            title={discOpen.name ?? discOpen.org_number}
                            close={() => setDiscOpen(null)}
                          >
                            <Facts
                              items={{
                                [l('Organisation number', 'Org.nr')]:
                                  discOpen.org_number,
                                [l('HQ city', 'Säte')]: discOpen.hq_city,
                                [l('Official domain', 'Officiell domän')]:
                                  discOpen.domain,
                                [l('Domain confidence', 'Domänkonfidens')]:
                                  discOpen.domain_confidence,
                                [l('Domain source', 'Domänkälla')]:
                                  discOpen.domain_source,
                                [l('ATS board', 'ATS-sida')]:
                                  discOpen.ats_board,
                                [l('Discovery method', 'Upptäcktsmetod')]:
                                  discOpen.discovery_method,
                                [l('Lifecycle state', 'Livscykelstatus')]:
                                  discOpen.lifecycle_state,
                                [l('Health state', 'Hälsostatus')]:
                                  discOpen.health_state,
                                [l('Failure category', 'Felkategori')]:
                                  discOpen.failure_category,
                                [l('Open ads', 'Öppna annonser')]:
                                  discOpen.open_ads,
                                [l('Historical ads', 'Historiska annonser')]:
                                  discOpen.historical_ads,
                                [l('TED awards', 'TED-kontrakt')]:
                                  discOpen.ted_awards,
                                [l('Priority score', 'Prioritetspoäng')]:
                                  `${discOpen.priority_score} (${discOpen.priority_tier})`,
                                [l('Priority reasons', 'Prioritetsgrunder')]:
                                  discOpen.priority_reasons.join(', ') || '—',
                                [l('Next step', 'Nästa steg')]:
                                  discOpen.next_step,
                                [l('Last checked', 'Senast kontrollerad')]:
                                  discOpen.last_checked_at,
                              }}
                            />
                          </Inspect>
                        )}
                      </>
                    )}
                  </>
                )}

                <h2>
                  {l(
                    'Web Discovery (Tavily) conversion funnel',
                    'Konverteringstratt för Web Discovery (Tavily)',
                  )}
                </h2>
                <p>
                  {l(
                    'Only boards explicitly listed in web_candidates.json are attributed to Web Discovery. Discovery candidates are never counted as job advertisements.',
                    'Endast karriärsidor i web_candidates.json tillskrivs Web Discovery. Upptäckta kandidater räknas aldrig som jobbannonser.',
                  )}
                </p>
                <Facts
                  items={{
                    [l('Artifact status', 'Artifaktstatus')]:
                      intel.source_intelligence.discovery_funnel.availability ??
                      'available',
                    [l('Provider', 'Leverantör')]:
                      intel.source_intelligence.discovery_funnel.provider,
                    [l('Last run date', 'Senaste kördatum')]:
                      intel.source_intelligence.discovery_funnel.day,
                    [l('Monthly queries used', 'Förbrukade frågor (månad)')]:
                      intel.source_intelligence.discovery_funnel.used_month !=
                      null
                        ? `${fmt(intel.source_intelligence.discovery_funnel.used_month)} / ${fmt(intel.source_intelligence.discovery_funnel.monthly_cap)}`
                        : null,
                    [l('Remaining monthly budget', 'Återstående månadsbudget')]:
                      intel.source_intelligence.discovery_funnel
                        .remaining_budget,
                    [l('Unique candidates', 'Unika kandidater')]:
                      intel.source_intelligence.discovery_funnel
                        .total_candidates,
                    [l('Detected ATS boards', 'Upptäckta ATS-sidor')]:
                      intel.source_intelligence.discovery_funnel
                        .detected_boards,
                    [l(
                      'Net-new ATS boards (Tavily-only)',
                      'Nettonya ATS-sidor (endast Tavily)',
                    )]:
                      intel.source_intelligence.discovery_funnel.net_new_boards,
                    [l('Verified ATS boards', 'Verifierade ATS-sidor')]:
                      intel.source_intelligence.discovery_funnel
                        .verified_boards,
                    [l('Active ATS boards', 'Aktiva ATS-sidor')]:
                      intel.source_intelligence.discovery_funnel.active_boards,
                    [l(
                      'Canonical open Data/IT jobs',
                      'Kanoniska öppna Data/IT-jobb',
                    )]:
                      intel.source_intelligence.discovery_funnel
                        .canonical_open_it_jobs,
                    [l(
                      'Exclusive open Data/IT jobs',
                      'Exklusiva öppna Data/IT-jobb',
                    )]:
                      intel.source_intelligence.discovery_funnel
                        .exclusive_open_it_jobs,
                  }}
                />
              </>
            )
          })()
        ) : (
          <Missing loading={!!intelligenceUrl && intel === undefined} />
        ))}

      {tab === 'annual_reports' &&
        (intel ? (
          <>
            <h2>
              {l(
                'Bolagsverket public bulk annual-report coverage',
                'Täckning för Bolagsverkets publika årsredovisningar',
              )}
            </h2>
            <Facts
              items={{
                [l('Processed archives', 'Inlästa arkiv')]:
                  intel.annual_reports.progress.processed_archives,
                [l('Remaining backlog', 'Återstående arkiv')]:
                  intel.annual_reports.progress.remaining_archives,
                [l('Total archives', 'Totalt antal arkiv')]:
                  intel.annual_reports.progress.total_archives,
                [l('Estimated runs remaining', 'Uppskattade körningar kvar')]:
                  intel.annual_reports.progress.estimated_runs_remaining,
                [l('Matched organisations', 'Matchade bolag')]:
                  intel.annual_reports.progress.matched_organisations,
                [l('Latest available archive', 'Senaste tillgängliga arkiv')]:
                  intel.annual_reports.progress.latest_available,
                [l('Latest committed archive', 'Senast inlästa arkiv')]:
                  intel.annual_reports.progress.latest_committed,
                [l('Files read last run', 'Filer lästa senaste körning')]:
                  intel.annual_reports.progress.files_read_last_run,
                [l(
                  'Newly followed since last run',
                  'Nya bolag sedan senaste körning',
                )]: intel.annual_reports.progress.newly_followed_unscanned,
              }}
            />

            <h2>
              {l('Financial year completeness', 'Räkenskapsår & fälttäckning')}
            </h2>
            <div className="dp-scroll">
              <table>
                <thead>
                  <tr>
                    <th>{l('Financial year', 'Räkenskapsår')}</th>
                    <th>{l('Organisations', 'Bolag')}</th>
                    <th>{l('Revenue', 'Omsättning')}</th>
                    <th>{l('Profit', 'Resultat')}</th>
                    <th>{l('Employees', 'Anställda')}</th>
                  </tr>
                </thead>
                <tbody>
                  {intel.annual_reports.years.map((y) => (
                    <tr key={y.year}>
                      <td>{y.year}</td>
                      <td>{fmt(y.organisations)}</td>
                      <td>{fmt(y.revenue_count)}</td>
                      <td>{fmt(y.profit_count)}</td>
                      <td>{fmt(y.employees_count)}</td>
                    </tr>
                  ))}
                </tbody>
              </table>
            </div>

            <h2>
              {l(
                'Employer × financial year matrix (top 100)',
                'Arbetsgivare × räkenskapsår (topp 100)',
              )}
            </h2>
            <div className="dp-scroll">
              <table>
                <thead>
                  <tr>
                    <th>{l('Employer', 'Arbetsgivare')}</th>
                    <th>{l('Sector', 'Sektor')}</th>
                    <th>2023</th>
                    <th>2024</th>
                    <th>2025</th>
                    <th>2026</th>
                  </tr>
                </thead>
                <tbody>
                  {intel.annual_reports.employer_matrix.map((row) => (
                    <tr key={row.org_number}>
                      <td>{row.name ?? row.org_number}</td>
                      <td>{row.sector}</td>
                      {(['2023', '2024', '2025', '2026'] as const).map((yr) => {
                        const v = row.years[yr]
                        return (
                          <td key={yr}>
                            {v === null
                              ? 'N/A'
                              : v
                                ? l('Yes', 'Ja')
                                : l('No', 'Nej')}
                          </td>
                        )
                      })}
                    </tr>
                  ))}
                </tbody>
              </table>
            </div>
          </>
        ) : (
          <Missing loading={!!intelligenceUrl && intel === undefined} />
        ))}

      {tab === 'contracts' &&
        (intel?.contract_intelligence ? (
          (() => {
            const ci = intel.contract_intelligence
            const es = ci.event_study
            const ba = intel.employer_coverage.brick_availability
            return (
              <>
                <p>
                  {l(
                    'Point-in-time-safe procurement intelligence anchored on TED published_date. Distinguishes verified TED facts, non-causal statistical overlap, and matched within-employer baselines.',
                    'Tidpunktssäker upphandlingsanalys förankrad i TED published_date. Skiljer på verifierade TED-fakta, icke-kausalt statistiskt överlapp och matchade baslinjer inom samma arbetsgivare.',
                  )}
                </p>

                <h2>
                  {l('Procurement data inventory', 'Upphandlingsinventering')}
                </h2>
                <Facts
                  items={{
                    [l('Resolved TED awards', 'Kopplade TED-tilldelningar')]:
                      ci.inventory.resolved_awards,
                    [l('Distinct notices', 'Unika annonser')]:
                      ci.inventory.distinct_notices,
                    [l('Distinct Swedish suppliers', 'Unika leverantörer')]:
                      ci.inventory.distinct_suppliers,
                    [l('eForms coverage', 'eForms-täckning')]:
                      ci.inventory.eforms_pct != null
                        ? `${ci.inventory.eforms_pct}%`
                        : '—',
                    [l('With decision date', 'Med beslutsdatum')]:
                      ci.inventory.with_decision_date_pct != null
                        ? `${ci.inventory.with_decision_date_pct}%`
                        : '—',
                    [l('With signed date', 'Med signeringsdatum')]:
                      ci.inventory.with_signed_date_pct != null
                        ? `${ci.inventory.with_signed_date_pct}%`
                        : '—',
                    [l('Framework share', 'Ramavtalsandel')]:
                      ci.inventory.framework_pct != null
                        ? `${ci.inventory.framework_pct}%`
                        : '—',
                    [l(
                      'Single-winner direct awards',
                      'Ensam direkt tilldelning',
                    )]: ci.inventory.single_winner_direct_count,
                  }}
                />

                <h2>
                  {l(
                    'Contract-to-job match distribution (non-causal)',
                    'Fördelning av kontrakt-till-jobb-matchningar (ej kausal)',
                  )}
                </h2>
                <Facts
                  items={{
                    [l('Total observed pairs', 'Totalt observerade par')]:
                      ci.match_distribution.total_matches,
                    [l('Verified reference', 'Verifierad referens')]:
                      ci.match_distribution.tiers.verified_reference ?? 0,
                    [l('Strong inferred', 'Stark indikator')]:
                      ci.match_distribution.tiers.strong_inferred ?? 0,
                    [l('Weak inferred', 'Svag indikator')]:
                      ci.match_distribution.tiers.weak_inferred ?? 0,
                    [l(
                      'Pre-award (-30 to -1d)',
                      'Före publicering (-30 till -1d)',
                    )]: ci.match_distribution.tiers.pre_award ?? 0,
                    [l(
                      'Strong with skill overlap',
                      'Starka med tekniköverlapp',
                    )]:
                      ci.match_distribution.strong_with_skills_pct != null
                        ? `${ci.match_distribution.strong_with_skills_pct}%`
                        : '—',
                    [l(
                      'Avg competing contracts / job',
                      'Snitt konkurrerande kontrakt / jobb',
                    )]: ci.match_distribution.avg_competing_contracts ?? '—',
                  }}
                />

                {es.status === 'ok' && es.ml_readiness && (
                  <>
                    <h2>
                      {l(
                        'Point-in-time event study & ML readiness',
                        'Tidpunktssäker händelsestudie & ML-mognad',
                      )}
                    </h2>
                    <p>
                      <Badge value="warn" />{' '}
                      <strong>
                        {l(
                          'Not ready for causal/timing ML',
                          'Ej redo för kausal/tidsmässig ML',
                        )}
                        :
                      </strong>{' '}
                      {es.ml_readiness.summary}
                    </p>
                    <Facts
                      items={{
                        [l('Anchor date', 'Ankardatum')]:
                          es.anchor_date ?? 'published_date',
                        [l('Unbiased window', 'Osnedvridet fönster')]:
                          es.window_start && es.window_end
                            ? `${es.window_start} .. ${es.window_end}`
                            : '—',
                        [l(
                          'Complete 60d follow-up days',
                          'Kompletta 60d-dagar',
                        )]: es.complete_60d_days ?? 0,
                        [l('60d post-award ad rate', '60d annonsandel')]:
                          es.post_award_rates?.rate_60d_pct != null
                            ? `${es.post_award_rates.rate_60d_pct}%`
                            : '—',
                        [l('60d junior ad rate', '60d juniorandel')]:
                          es.post_award_rates?.junior_60d_pct != null
                            ? `${es.post_award_rates.junior_60d_pct}%`
                            : '—',
                      }}
                    />

                    {es.matched_controls && es.matched_controls.length > 0 && (
                      <>
                        <h3>
                          {l(
                            'Matched same-employer 60-day controls (±60d clean buffer)',
                            'Matchade 60-dagarskontroller inom samma arbetsgivare (±60d buffert)',
                          )}
                        </h3>
                        <div className="dp-scroll">
                          <table>
                            <thead>
                              <tr>
                                <th>{l('Cohort', 'Kohort')}</th>
                                <th>{l('Events', 'Händelser')}</th>
                                <th>{l('Employers', 'Arbetsgivare')}</th>
                                <th>
                                  {l('Treated 60d', 'Efter tilldelning 60d')}
                                </th>
                                <th>{l('Control 60d', 'Kontroll 60d')}</th>
                                <th>{l('Diff (pp)', 'Skillnad (pp)')}</th>
                                <th>{l('95% CI (pp)', '95% KI (pp)')}</th>
                                <th>{l('p-value', 'p-värde')}</th>
                                <th>{l('Placebo (pp)', 'Placebo (pp)')}</th>
                              </tr>
                            </thead>
                            <tbody>
                              {es.matched_controls.map((mc) => (
                                <tr key={mc.cohort}>
                                  <td>
                                    <code>{mc.cohort}</code>
                                  </td>
                                  <td>{fmt(mc.events)}</td>
                                  <td>{fmt(mc.employers)}</td>
                                  <td>
                                    {mc.treated_60d_pct != null
                                      ? `${mc.treated_60d_pct}%`
                                      : '—'}
                                  </td>
                                  <td>
                                    {mc.control_60d_pct != null
                                      ? `${mc.control_60d_pct}%`
                                      : '—'}
                                  </td>
                                  <td>
                                    {mc.diff_pp != null
                                      ? `${mc.diff_pp > 0 ? '+' : ''}${mc.diff_pp}`
                                      : '—'}
                                  </td>
                                  <td>
                                    {mc.ci95_low_pp != null &&
                                    mc.ci95_high_pp != null
                                      ? `[${mc.ci95_low_pp}, ${mc.ci95_high_pp}]`
                                      : '—'}
                                  </td>
                                  <td>
                                    {mc.p_value != null ? mc.p_value : '—'}
                                  </td>
                                  <td>
                                    {mc.placebo_diff_pp != null
                                      ? `${mc.placebo_diff_pp > 0 ? '+' : ''}${mc.placebo_diff_pp}`
                                      : '—'}
                                  </td>
                                </tr>
                              ))}
                            </tbody>
                          </table>
                        </div>
                      </>
                    )}
                  </>
                )}

                {ba && ba.by_source.length > 0 && (
                  <>
                    <h2>
                      {l(
                        'Employer Brick availability on open canonical Data/IT ads',
                        'Tillgänglighet för Arbetsgivarbricka på öppna Data/IT-annonser',
                      )}
                    </h2>
                    <Facts
                      items={{
                        [l(
                          'Open canonical Data/IT ads',
                          'Öppna kanoniska Data/IT-annonser',
                        )]: ba.open_jobs,
                        [l('With valid org.nr', 'Med giltigt org.nr')]:
                          ba.with_org_number,
                        [l(
                          'With Employer Brick profile',
                          'Med Arbetsgivarbricka',
                        )]:
                          `${fmt(ba.with_employer_brick)} (${ba.coverage_pct ?? 0}%)`,
                      }}
                    />
                    <div className="dp-scroll">
                      <table>
                        <thead>
                          <tr>
                            <th>{l('Canonical source', 'Kanonisk källa')}</th>
                            <th>{l('Open IT jobs', 'Öppna IT-jobb')}</th>
                            <th>{l('Valid org.nr', 'Giltigt org.nr')}</th>
                            <th>{l('Employer Brick', 'Arbetsgivarbricka')}</th>
                            <th>{l('Coverage', 'Täckning')}</th>
                          </tr>
                        </thead>
                        <tbody>
                          {ba.by_source.map((s) => (
                            <tr key={s.source}>
                              <td>
                                <code>{s.source}</code>
                              </td>
                              <td>{fmt(s.open_jobs)}</td>
                              <td>{fmt(s.with_org_number)}</td>
                              <td>{fmt(s.with_employer_brick)}</td>
                              <td>
                                {s.coverage_pct != null
                                  ? `${s.coverage_pct}%`
                                  : '—'}
                              </td>
                            </tr>
                          ))}
                        </tbody>
                      </table>
                    </div>
                  </>
                )}

                {ci.top_suppliers.length > 0 && (
                  <>
                    <h2>
                      {l(
                        'Top resolved public IT procurement suppliers',
                        'Största kopplade leverantörer av offentliga IT-kontrakt',
                      )}
                    </h2>
                    <div className="dp-scroll">
                      <table>
                        <thead>
                          <tr>
                            <th>{l('Employer', 'Arbetsgivare')}</th>
                            <th>{l('Org.nr', 'Org.nr')}</th>
                            <th>{l('TED awards', 'TED-tilldelningar')}</th>
                            <th>{l('Active IT jobs', 'Aktiva IT-jobb')}</th>
                            <th>
                              {l('Historical IT jobs', 'Historiska IT-jobb')}
                            </th>
                            <th>{l('Strong matches', 'Starka matchningar')}</th>
                            <th>{l('Financials', 'Ekonomi')}</th>
                          </tr>
                        </thead>
                        <tbody>
                          {ci.top_suppliers.map((s) => (
                            <tr key={s.org_number}>
                              <td>{s.name ?? s.org_number}</td>
                              <td>
                                <code>{s.org_number}</code>
                              </td>
                              <td>{fmt(s.awards)}</td>
                              <td>{fmt(s.active_it_jobs)}</td>
                              <td>{fmt(s.historical_it_jobs)}</td>
                              <td>{fmt(s.strong_matches)}</td>
                              <td>
                                {s.has_financials ? <Badge value="ok" /> : '—'}
                              </td>
                            </tr>
                          ))}
                        </tbody>
                      </table>
                    </div>
                  </>
                )}
              </>
            )
          })()
        ) : (
          <Missing loading={!!intelligenceUrl && intel === undefined} />
        ))}

      {tab === 'reconciliation' &&
        (intel ? (
          <>
            <h2>
              {l(
                'Canonical warehouse vs. published delivery',
                'Kanoniskt datalager mot publicerad leverans',
              )}
            </h2>
            <Facts
              items={{
                [l('dim_job open Data/IT', 'dim_job öppna Data/IT')]:
                  intel.reconciliation.summary.dim_job_open_it,
                [l(
                  'dim_job Platsbanken primary',
                  'dim_job Platsbanken primär',
                )]: intel.reconciliation.summary.dim_platsbanken_open_it,
                [l('dim_job external-only', 'dim_job externt exklusiva')]:
                  intel.reconciliation.summary.dim_external_only_open_it,
                [l('ads.json open non-dup', 'ads.json öppna ej dubblett')]:
                  intel.reconciliation.summary.platsbanken_store_open_non_dup,
                [l(
                  'Same-source Platsbanken canonical merges',
                  'Sammanslagna inom Platsbanken',
                )]:
                  intel.reconciliation.summary
                    .platsbanken_same_source_canonical_merges,
                [l(
                  'Platsbanken exact duplicates',
                  'Exakta Platsbanken-dubbletter',
                )]:
                  intel.reconciliation.summary
                    .platsbanken_open_exact_duplicates,
                [l(
                  'Expected published total (ads + links)',
                  'Förväntad leverans (ads + links)',
                )]: intel.reconciliation.summary.expected_published_total,
              }}
            />

            <h2>
              {l(
                'Job growth & index reconciliation',
                'Jobbtillväxt & indexavstämning',
              )}
            </h2>
            {intel.job_growth ? (
              (() => {
                const jg = intel.job_growth
                const winKeys = ['latest_comparable', '24h', '7d', '30d']
                const winLabels: Record<string, string> = {
                  latest_comparable: l('Latest release', 'Senaste release'),
                  '24h': l('Last 24h', 'Senaste 24h'),
                  '7d': l('Last 7d', 'Senaste 7d'),
                  '30d': l('Last 30d', 'Senaste 30d'),
                }
                const activeWin = jg.windows[growthWin]
                return (
                  <>
                    <div className="dp-tools">
                      {winKeys.map((wk) => {
                        const w = jg.windows[wk]
                        const avail = w?.availability === 'available'
                        return (
                          <button
                            key={wk}
                            type="button"
                            aria-pressed={growthWin === wk}
                            disabled={!avail}
                            onClick={() => setGrowthWin(wk)}
                          >
                            {winLabels[wk]}
                          </button>
                        )
                      })}
                    </div>
                    {activeWin?.availability === 'available' ? (
                      <div className="dp-scroll">
                        <table>
                          <thead>
                            <tr>
                              <th>{l('Component', 'Komponent')}</th>
                              <th className="dp-num">{l('Jobs', 'Jobb')}</th>
                            </tr>
                          </thead>
                          <tbody>
                            <tr>
                              <td>
                                {l(
                                  'Opening active canonical IT jobs',
                                  'Ingående aktiva Data/IT-jobb',
                                )}
                              </td>
                              <td className="dp-num">
                                {fmt(activeWin.opening_active)}
                              </td>
                            </tr>
                            <tr>
                              <td>
                                {l(
                                  '+ New from existing sources',
                                  '+ Nya från befintliga källor',
                                )}
                              </td>
                              <td className="dp-num">
                                +{fmt(activeWin.added_existing_sources)}
                              </td>
                            </tr>
                            <tr>
                              <td>
                                {l(
                                  '+ New from newly discovered sources',
                                  '+ Nya från nyupptäckta källor',
                                )}
                              </td>
                              <td className="dp-num">
                                +{fmt(activeWin.added_newly_discovered_sources)}
                              </td>
                            </tr>
                            <tr>
                              <td>
                                {l('+ Reopened jobs', '+ Återöppnade jobb')}
                              </td>
                              <td className="dp-num">
                                +{fmt(activeWin.reopened)}
                              </td>
                            </tr>
                            <tr>
                              <td>
                                {l('− Confirmed closed', '− Bekräftat stängda')}
                              </td>
                              <td className="dp-num">
                                −{fmt(activeWin.removed_confirmed_closed)}
                              </td>
                            </tr>
                            <tr>
                              <td>
                                {l(
                                  '− Expired past deadline',
                                  '− Utgångna efter sista datum',
                                )}
                              </td>
                              <td className="dp-num">
                                −{fmt(activeWin.removed_expired)}
                              </td>
                            </tr>
                            <tr>
                              <td>
                                {l(
                                  '− Deduplication merges',
                                  '− Sammanslagningar (dedup)',
                                )}
                              </td>
                              <td className="dp-num">
                                −{fmt(activeWin.removed_dedup_merge)}
                              </td>
                            </tr>
                            <tr>
                              <td>
                                {l(
                                  '− Temporarily unavailable source',
                                  '− Tillfälligt otillgänglig källa',
                                )}
                              </td>
                              <td className="dp-num">
                                −{fmt(activeWin.removed_source_unavailable)}
                              </td>
                            </tr>
                            <tr>
                              <td>
                                {l(
                                  '− Reclassified / other',
                                  '− Omklassificerade / övrigt',
                                )}
                              </td>
                              <td className="dp-num">
                                −{fmt(activeWin.removed_reclassified_or_other)}
                              </td>
                            </tr>
                            <tr>
                              <td>
                                <strong>
                                  {l(
                                    'Closing active canonical IT jobs',
                                    'Utgående aktiva Data/IT-jobb',
                                  )}
                                </strong>
                              </td>
                              <td className="dp-num">
                                <strong>{fmt(activeWin.closing_active)}</strong>
                              </td>
                            </tr>
                            <tr>
                              <td>
                                {l(
                                  'Unexplained difference',
                                  'Oförklarad differens',
                                )}
                              </td>
                              <td className="dp-num">
                                {fmt(activeWin.unexplained_diff)}
                              </td>
                            </tr>
                          </tbody>
                        </table>
                      </div>
                    ) : (
                      <p>
                        {l(
                          `Collecting prospective snapshots (${jg.snapshots_recorded} recorded). Reconciliation unlocks automatically once two comparable releases exist for this window.`,
                          `Samlar prospektiva ögonblicksbilder (${jg.snapshots_recorded} sparade). Avstämning aktiveras automatiskt när två jämförbara releaser finns för detta fönster.`,
                        )}
                      </p>
                    )}
                  </>
                )
              })()
            ) : (
              <Missing loading={false} />
            )}

            <h2>
              {l(
                'Stage-by-stage reconciliation by source',
                'Stegvis avstämning per källa',
              )}
            </h2>
            <div className="dp-scroll">
              <table>
                <thead>
                  <tr>
                    <th>{l('Source', 'Källa')}</th>
                    <th>{l('Total', 'Totalt')}</th>
                    <th>{l('Store', 'Lager')}</th>
                    <th>{l('Open', 'Öppna')}</th>
                    <th>{l('Relevant IT', 'Relevant IT')}</th>
                    <th>{l('Canonical', 'Kanoniska')}</th>
                    <th>{l('Exclusive', 'Exklusiva')}</th>
                    <th>
                      {l(
                        'Excluded / merged reasons',
                        'Orsaker (bortfall/sammanslagning)',
                      )}
                    </th>
                  </tr>
                </thead>
                <tbody>
                  {intel.reconciliation.sources.map((s) => (
                    <tr key={s.source}>
                      <td>{s.source}</td>
                      <td>{fmt(s.total_rows)}</td>
                      <td>{fmt(s.store_rows)}</td>
                      <td>{fmt(s.open_rows)}</td>
                      <td>{fmt(s.open_relevant_rows)}</td>
                      <td>{fmt(s.canonical_open_it)}</td>
                      <td>{fmt(s.exclusive_open_it)}</td>
                      <td>
                        <small>
                          {Object.entries(s.reasons)
                            .filter(([, v]) => v > 0)
                            .map(([k, v]) => `${k}=${fmt(v)}`)
                            .join(', ') || '—'}
                        </small>
                      </td>
                    </tr>
                  ))}
                </tbody>
              </table>
            </div>

            {intel.geographic_quality &&
              intel.geographic_quality.by_source.length > 0 && (
                <>
                  <h2>
                    {l(
                      'Geographic normalization quality by source',
                      'Geografisk normaliseringskvalitet per källa',
                    )}
                  </h2>
                  <Facts
                    items={{
                      [l('Active Data/IT ads', 'Aktiva Data/IT-annonser')]:
                        intel.geographic_quality.summary.active_ads,
                      [l('Municipality resolved', 'Kommun identifierad')]:
                        `${fmt(intel.geographic_quality.summary.municipality_resolved)} (${intel.geographic_quality.summary.municipality_pct}%)`,
                      [l('County only', 'Endast län')]:
                        intel.geographic_quality.summary.county_only,
                      [l('Remote', 'Distans')]:
                        intel.geographic_quality.summary.remote,
                      [l('Nationwide', 'Hela Sverige')]:
                        intel.geographic_quality.summary.nationwide,
                      [l('Unresolved', 'Oupplöst')]:
                        intel.geographic_quality.summary.unresolved,
                    }}
                  />
                  <div className="dp-scroll">
                    <table>
                      <thead>
                        <tr>
                          <th>{l('Source', 'Källa')}</th>
                          <th>{l('Active IT', 'Aktiva IT')}</th>
                          <th>{l('Municipality', 'Kommun')}</th>
                          <th>%</th>
                          <th>{l('County only', 'Endast län')}</th>
                          <th>{l('Remote', 'Distans')}</th>
                          <th>{l('Nationwide', 'Hela Sverige')}</th>
                          <th>{l('Unresolved', 'Oupplöst')}</th>
                        </tr>
                      </thead>
                      <tbody>
                        {intel.geographic_quality.by_source.map((g) => (
                          <tr key={g.source}>
                            <td>{g.source}</td>
                            <td>{fmt(g.active_ads)}</td>
                            <td>{fmt(g.municipality_resolved)}</td>
                            <td>{g.municipality_pct}%</td>
                            <td>{fmt(g.county_only)}</td>
                            <td>{fmt(g.remote)}</td>
                            <td>{fmt(g.nationwide)}</td>
                            <td>{fmt(g.unresolved)}</td>
                          </tr>
                        ))}
                      </tbody>
                    </table>
                  </div>
                </>
              )}

            <h2>
              {l(
                'Data quality & deduplication diagnostics',
                'Datakvalitet & dubblettdiagnostik',
              )}
            </h2>
            <div className="dp-scroll">
              <table>
                <thead>
                  <tr>
                    <th>{l('Indicator', 'Indikator')}</th>
                    <th>{l('Category', 'Kategori')}</th>
                    <th>{l('Count', 'Antal')}</th>
                    <th>{l('Sample records', 'Exempelposter')}</th>
                  </tr>
                </thead>
                <tbody>
                  {intel.quality_diagnostics.map((q) => (
                    <tr key={q.id}>
                      <td>{q.label}</td>
                      <td>
                        <code>{q.kind}</code>
                      </td>
                      <td>{fmt(q.count)}</td>
                      <td>
                        {q.samples && q.samples.length > 0
                          ? q.samples.slice(0, 5).map((cid) => (
                              <button
                                key={cid}
                                type="button"
                                onClick={() => go({ view: 'inspect', id: cid })}
                              >
                                <code>{cid}</code> →
                              </button>
                            ))
                          : '—'}
                      </td>
                    </tr>
                  ))}
                </tbody>
              </table>
            </div>
          </>
        ) : (
          <Missing loading={!!intelligenceUrl && intel === undefined} />
        ))}
    </>
  )
}
