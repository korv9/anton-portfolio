import { useState } from 'react'
import { l } from '../i18n'
import { parseTimestamp, syncAge } from '../jobs/query'
import { Badge, Facts, Inspect, Models, Missing } from './parts'
import {
  date,
  fmt,
  problem,
  related,
  unknown,
  useFile,
  type Catalog,
  type Intelligence,
  type Navigate,
  type Run,
} from './model'

const streams: Record<string, string> = {
  job_assistant: 'JobStream',
  job_search: 'JobSearch',
  job_ats: 'ATS',
  job_links: 'JobAd Links',
  job_jsearch: 'JSearch',
  ted: 'TED',
  ted_results: 'eForms',
  register: 'SCB',
  annual_reports: 'Bolagsverket · iXBRL',
  varsel: 'Varsel',
  companies: 'Bolagsverket API',
  ats_discovery: 'ATS discovery',
  web_discovery: 'Web discovery',
  history: 'JobTech archive',
  industry: 'Industry',
  seniority: 'Seniority',
  ted_nlp: 'TED NLP',
}
const aliases: Record<string, string> = {
  job_assistant: 'platsbanken',
  job_ats: 'ats',
  job_jsearch: 'jsearch',
  job_links: 'job_links',
}
const feeds: Record<string, string> = {
  job_search: 'job_assistant',
  annual_reports: 'job_assistant_companies',
  register: 'job_assistant_companies',
  industry: 'job_assistant_companies',
  companies: 'job_assistant_companies',
  ted_results: 'ted',
  history: 'job_assistant_history',
  ats_discovery: 'job_ats',
}
export const feed = (k: string) => feeds[k] ?? k
export type Ingestion = {
  subjects: Record<
    string,
    {
      last_success_at?: string
      recorded_at?: string
      outcome: string
      sources: {
        source_key: string
        fetched_at?: string
        last_attempt_at?: string
        errors?: number
      }[]
    }
  >
}
type Ops = {
  cat?: Catalog | null
  runs: Run[]
  go: Navigate
  ingest?: Ingestion | null
}
function latest({ runs, ingest, cat }: Ops) {
  return Object.entries(streams).map(([key, title]) => {
    const candidate = runs.find((r) => r.stages.some((s) => s.source === key))
    const last = candidate?.stages.find((s) => s.source === key)
    const logged = cat?.source_log?.[key]
    const useLog =
      logged &&
      (!last || Date.parse(logged.completed_at) > Date.parse(last.completed_at))
    const run = useLog ? undefined : candidate
    const stage = useLog
      ? {
          ...logged,
          step: key,
          metrics: { ...(last?.metrics ?? {}), ...(logged.metrics ?? {}) },
        }
      : last
    const core = ['job_assistant', 'job_search'].includes(key)
    const feedKey = feed(key)
    const log = ingest?.subjects?.[
      core ? 'job_assistant' : 'job_enrichment'
    ]?.sources?.find((s) => s.source_key === key || s.source_key === feedKey)
    const contribution = cat?.coverage?.sources.find(
      (s) => s.name === aliases[key],
    )
    return {
      key,
      title,
      run,
      stage,
      core,
      contribution,
      log,
      status:
        key === 'job_ats' &&
        cat?.coverage?.ats.failed &&
        (!stage || ['success', 'cached'].includes(stage.status))
          ? 'partial'
          : (stage?.status ?? (log?.errors ? 'degraded' : 'unknown')),
    }
  })
}
function explainSource(
  key: string,
  status: string,
  reason: string | null | undefined,
  lastData: string | null | undefined,
  completeness?:
    NonNullable<Intelligence['source_health']>[string]['completeness'] | null,
): string {
  const at = lastData ? date(lastData) : null
  if (reason === 'already_reconciled_today') {
    return l(
      at
        ? `Daily reconciliation completed at ${at}. JobStream continues processing incremental updates.`
        : 'Daily reconciliation already completed today. JobStream continues processing incremental updates.',
      at
        ? `Daglig avstämning slutförd ${at}. JobStream fortsätter hämta löpande ändringar.`
        : 'Daglig avstämning redan slutförd idag. JobStream fortsätter hämta löpande ändringar.',
    )
  }
  if (reason === 'already_fetched_today') {
    return l(
      at
        ? `Today's snapshot (${at}) reused to preserve the daily API quota.`
        : "Today's snapshot reused to preserve the daily API quota.",
      at
        ? `Dagens ögonblicksbild (${at}) återanvänds för att spara den dagliga API-kvoten.`
        : 'Dagens ögonblicksbild återanvänds för att spara den dagliga API-kvoten.',
    )
  }
  if (reason === 'already_polled_today' || reason === 'no_boards_due') {
    return l(
      'Career boards already polled within today’s schedule; unchanged boards use conditional ETag/304 checks.',
      'Karriärsidor är redan kontrollerade idag; oförändrade sidor använder villkorlig ETag/304.',
    )
  }
  if (
    reason === 'daily_pacing_limit' ||
    reason === 'daily_pacing_or_cooldown'
  ) {
    return l(
      'Paused by daily budget pacing or query cooldown to preserve the monthly Tavily limit.',
      'Pausad av daglig budgetstyrning eller fråge-cooldown för att hålla månadsgränsen i Tavily.',
    )
  }
  if (reason === 'queries_in_cooldown') {
    return l(
      'No eligible searches remain right now; recent queries are within their cooldown window.',
      'Inga nya sökningar kvar just nu; nyligen körda frågor ligger i cooldown-fönster.',
    )
  }
  if (reason === 'monthly_budget_exhausted') {
    return l(
      'Monthly search budget reached; discovery resumes automatically next month.',
      'Månadens sökbudget är förbrukad; upptäckt återupptas automatiskt nästa månad.',
    )
  }
  if (reason === 'upstream_incident') {
    return l(
      `Paused while an upstream incident is open. The site still uses the data last collected${at ? ` ${at}` : ''}, which is not being updated.`,
      `Pausad medan en incident hos källan är öppen. Sajten använder fortfarande data som senast hämtades${at ? ` ${at}` : ''} och som inte uppdateras.`,
    )
  }
  if (reason === 'intentionally_disabled' || status === 'skipped_disabled') {
    return l(
      'Intentionally disabled while external API credentials are pending.',
      'Avsiktligt inaktiverad i väntan på externa API-uppgifter.',
    )
  }
  if (reason === 'disabled_or_missing_key' || reason === 'missing_api_key') {
    return l(
      'Integration is disabled or its API key is not configured in this environment.',
      'Integrationen är inaktiverad eller saknar API-nyckel i denna miljö.',
    )
  }
  if (reason === 'artifact_missing') {
    return l(
      'Discovery status artifact was not restored for this catalog build.',
      'Statusfilen för upptäckt återställdes inte i detta katalogbygge.',
    )
  }
  if (
    reason === 'partial_board_failures' &&
    completeness &&
    completeness.total
  ) {
    const failed = Math.max(0, completeness.total - completeness.current)
    return l(
      `${fmt(completeness.current)} of ${fmt(completeness.total)} boards verified; ${fmt(failed)} require attention. Previously valid positions are retained per retention policy.`,
      `${fmt(completeness.current)} av ${fmt(completeness.total)} sidor verifierade; ${fmt(failed)} kräver uppmärksamhet. Tidigare verifierade annonser behålls enligt lagringspolicyn.`,
    )
  }
  if (reason === 'backlog_in_progress' && completeness && completeness.total) {
    const rem = Math.max(0, completeness.total - completeness.current)
    return l(
      `${fmt(completeness.current)} of ${fmt(completeness.total)} historical archives processed; ${fmt(rem)} remain in bounded backfill.`,
      `${fmt(completeness.current)} av ${fmt(completeness.total)} historiska arkiv inlästa; ${fmt(rem)} återstår i begränsad ikappkörning.`,
    )
  }
  if (reason === 'archive_transfer_error') {
    return l(
      'Archive download hit a transient network or transfer limit; previously committed archives remain intact.',
      'Arkivhämtningen träffade ett tillfälligt nätverks- eller överföringsfel; tidigare inlästa arkiv är intakta.',
    )
  }
  if (key === 'job_search') {
    return l(
      'Daily reconciliation pass over the Platsbanken store (JobStream handles incremental updates).',
      'Daglig avstämning mot Platsbanken-lagret (JobStream hanterar löpande uppdateringar).',
    )
  }
  if (status === 'cached') {
    return l(
      'Reason unavailable for this historical execution.',
      'Orsak saknas för denna historiska körning.',
    )
  }
  return ''
}

export function Sources(
  props: Ops & { selected: string; intelligenceUrl?: string },
) {
  const { cat, go, intelligenceUrl } = props
  const intel = useFile<Intelligence>(
    intelligenceUrl ?? '',
    (d) => d.schema === 1 && !!d.reconciliation && !!d.employer_coverage,
  )
  const rows = latest(props)
  const chosen = rows.find((s) => s.key === props.selected)
  const chosenHealth = chosen ? intel?.source_health?.[chosen.key] : undefined
  const roots =
    cat?.tables
      .filter(
        (t) => t.layer === 'bronze' && t.sources.includes(feed(props.selected)),
      )
      .map((t) => t.name) ?? []
  const impact = cat
    ? [...new Set(roots.flatMap((n) => [n, ...related(cat.tables, n, false)]))]
    : []
  return (
    <>
      <h1>{l('Sources', 'Källor')}</h1>
      <p>
        {l(
          'Execution outcome, operational health, and data freshness are shown separately. Coverage counts open Data/IT jobs in the active catalog build.',
          'Körutfall, driftstatus och datafärskhet visas separat. Täckningen avser öppna Data/IT-jobb i det aktiva katalogbygget.',
        )}
      </p>
      <div className="dp-scroll">
        <table>
          <thead>
            <tr>
              {[
                l('Source', 'Källa'),
                l('Health', 'Hälsa'),
                l('Execution', 'Utfall'),
                l('Freshness', 'Färskhet'),
                l('Last data', 'Senaste data'),
                l('Jobs / Progress', 'Jobb / Framsteg'),
                l('Exclusive', 'Exklusiva'),
                l('Employers', 'Arbetsgivare'),
              ].map((n) => (
                <th key={n}>{n}</th>
              ))}
            </tr>
          </thead>
          <tbody>
            {rows.map((s) => {
              const sh = intel?.source_health?.[s.key]
              const lastData =
                sh?.last_collection_at ??
                (s.stage as { last_collection_at?: string } | undefined)
                  ?.last_collection_at ??
                s.stage?.last_success_at ??
                s.log?.fetched_at
              const comp = sh?.completeness
              const progressCell = s.contribution
                ? fmt(s.contribution.jobs)
                : comp && comp.total
                  ? `${fmt(comp.current)} / ${fmt(comp.total)} ${comp.unit}`
                  : s.key === 'job_search'
                    ? l('Reconciles Platsbanken', 'Stämmer av Platsbanken')
                    : '—'
              return (
                <tr key={s.key} onClick={() => go({ source: s.key })}>
                  <td>
                    <button>{s.title} ↗</button>
                  </td>
                  <td>
                    <Badge value={sh?.health ?? s.status} />
                  </td>
                  <td>
                    <Badge value={sh?.execution_outcome ?? s.status} />
                  </td>
                  <td>{sh?.freshness ?? '—'}</td>
                  <td>{date(lastData)}</td>
                  <td>{progressCell}</td>
                  <td>{fmt(s.contribution?.exclusive)}</td>
                  <td>{fmt(s.contribution?.employers)}</td>
                </tr>
              )
            })}
          </tbody>
        </table>
      </div>
      {chosen &&
        (() => {
          const reason =
            chosenHealth?.reason_code ??
            (chosen.stage as { cache_reason?: string } | undefined)
              ?.cache_reason
          const lastData =
            chosenHealth?.last_collection_at ??
            (chosen.stage as { last_collection_at?: string } | undefined)
              ?.last_collection_at ??
            chosen.stage?.last_success_at ??
            chosen.log?.fetched_at
          const explanation = explainSource(
            chosen.key,
            chosenHealth?.execution_outcome ?? chosen.status,
            reason,
            lastData,
            chosenHealth?.completeness,
          )
          return (
            <Inspect
              title={chosen.title}
              close={() => go({ source: '' }, true)}
            >
              <div style={{ display: 'flex', gap: '0.5rem', flexWrap: 'wrap' }}>
                <Badge value={chosenHealth?.health ?? chosen.status} />
                <Badge
                  value={chosenHealth?.execution_outcome ?? chosen.status}
                />
                {chosenHealth?.freshness && (
                  <Badge value={chosenHealth.freshness} />
                )}
              </div>
              {explanation && <p>{explanation}</p>}
              <p>
                {l('Workflow schedule', 'Körschema')} ·{' '}
                {chosen.core ? '07 */4 * * *' : '37 */6 * * *'} UTC
                {chosenHealth?.cadence_hours
                  ? ` · ${l('Expected cadence', 'Förväntad kadens')}: ${chosenHealth.cadence_hours}h`
                  : ''}
              </p>
              {chosen.run && (
                <button
                  onClick={() =>
                    go({
                      view: 'runs',
                      run: chosen.run!.id,
                      attempt: String(chosen.run!.attempt),
                      stage: chosen.stage!.step,
                    })
                  }
                >
                  {l('Inspect run', 'Granska körning')} {chosen.run.id} →
                </button>
              )}
              <Facts
                items={{
                  [l('Role', 'Roll')]: chosenHealth?.role ?? null,
                  [l('Last stage', 'Senaste steg')]: date(
                    chosen.stage?.started_at,
                  ),
                  [l('Last data retrieval', 'Senaste datahämtning')]:
                    date(lastData),
                  [l('Last full success', 'Senast helt lyckad')]: date(
                    chosenHealth?.last_full_success_at ??
                      chosen.stage?.last_success_at,
                  ),
                  [l('Last file fetch', 'Senaste filhämtning')]: date(
                    chosen.log?.fetched_at,
                  ),
                  [l('Status reason', 'Orsakskod')]: reason ?? null,
                  ...chosen.stage?.metrics,
                  [l('Evidence', 'Underlag')]: chosen.run
                    ? 'GitHub Actions'
                    : chosen.stage
                      ? 'gold.fact_source_run'
                      : null,
                }}
              />
              {(chosen.key === 'jsearch' || chosen.key === 'job_jsearch') &&
                intel?.source_intelligence.jsearch_budget && (
                  <>
                    <h3>
                      {l('JSearch monthly API budget', 'JSearch månadsbudget')}
                    </h3>
                    <Facts
                      items={{
                        [l('Status', 'Status')]:
                          intel.source_intelligence.jsearch_budget.availability,
                        [l('Month', 'Månad')]:
                          intel.source_intelligence.jsearch_budget.month,
                        [l('Used / Cap', 'Förbrukat / Tak')]:
                          intel.source_intelligence.jsearch_budget.used_month !=
                          null
                            ? `${fmt(intel.source_intelligence.jsearch_budget.used_month)} / ${fmt(intel.source_intelligence.jsearch_budget.monthly_cap)}`
                            : `0 / ${fmt(intel.source_intelligence.jsearch_budget.monthly_cap)}`,
                        [l('Remaining', 'Återstående')]:
                          intel.source_intelligence.jsearch_budget
                            .remaining_budget,
                        [l('Requests last run', 'Anrop senaste körning')]:
                          intel.source_intelligence.jsearch_budget
                            .requests_last_run,
                        [l('Skip reason', 'Skipp-orsak')]:
                          intel.source_intelligence.jsearch_budget.skip_reason,
                      }}
                    />
                  </>
                )}
              {chosen.key === 'job_ats' && (
                <>
                  <h3>{l('Latest board snapshot', 'Senaste ATS-data')}</h3>
                  {Object.keys(cat?.coverage?.ats ?? {}).length ? (
                    <Facts
                      items={{
                        ...cat!.coverage!.ats,
                        ...(intel?.ats_health?.completeness
                          ? {
                              [l(
                                'Likely truncated / partial boards',
                                'Troligen kapade / delvisa sidor',
                              )]:
                                (intel.ats_health.completeness
                                  .likely_truncated ?? 0) +
                                (intel.ats_health.completeness
                                  .likely_truncated_100 ?? 0) +
                                (intel.ats_health.completeness.partial ?? 0),
                            }
                          : {}),
                      }}
                    />
                  ) : (
                    <Missing />
                  )}
                  {intel?.ats_health?.categories && (
                    <div
                      style={{
                        display: 'flex',
                        gap: '0.5rem',
                        flexWrap: 'wrap',
                        marginTop: '0.5rem',
                      }}
                    >
                      {Object.entries(intel.ats_health.categories)
                        .filter(
                          ([k, n]) => k !== 'active' && k !== 'empty' && n > 0,
                        )
                        .map(([k, n]) => (
                          <button
                            key={k}
                            onClick={() =>
                              go({ view: 'coverage', tab: 'ats', atsCat: k })
                            }
                          >
                            {k}: {fmt(n)} →
                          </button>
                        ))}
                    </div>
                  )}
                </>
              )}
              {chosen.key === 'web_discovery' && (
                <button
                  onClick={() => go({ view: 'coverage', tab: 'discovery' })}
                >
                  {l('Open Discovery funnel →', 'Öppna upptäcktstratt →')}
                </button>
              )}
              {chosen.key === 'annual_reports' && (
                <button
                  onClick={() =>
                    go({ view: 'coverage', tab: 'annual_reports' })
                  }
                >
                  {l(
                    'Open Annual reports matrix →',
                    'Öppna årsredovisningsmatris →',
                  )}
                </button>
              )}
              <h3>
                {l(
                  'Affected models by source group',
                  'Berörda modeller per källgrupp',
                )}
              </h3>
              <Models names={impact} go={go} />
            </Inspect>
          )
        })()}
    </>
  )
}

type PipelineStageId =
  'sources' | 'bronze' | 'silver' | 'gold' | 'publication' | 'jobbricks'

export function Overview(
  props: Ops & {
    published?: string
    cursor?: string | null
    now: Date
  },
) {
  const { cat, go, ingest, now } = props
  const [stage, setStage] = useState<PipelineStageId>('sources')
  const [traceId, setTraceId] = useState('')
  const c = cat?.coverage
  const subjects = ingest?.subjects
  const clocks: [string, string | undefined | null, number][] = [
    [
      l('Successful ingestion', 'Lyckad inläsning'),
      subjects?.job_assistant?.last_success_at ??
        (subjects?.job_assistant?.outcome === 'success'
          ? subjects.job_assistant.recorded_at
          : undefined) ??
        cat?.source_log?.job_assistant?.completed_at,
      8,
    ],
    [l('Publication', 'Publicering'), props.published ?? cat?.generated_at, 8],
    ['JobStream', props.cursor, 8],
    [
      l('Enrichment', 'Berikning'),
      subjects?.job_enrichment?.last_success_at,
      48,
    ],
  ]
  const issues = latest(props).filter((s) => problem(s.status))
  const prev = cat?.history?.[0]
  const prior = prev?.coverage?.open_jobs
  const checks = cat?.tests ?? []
  const passCount = checks.filter((t) => t.status === 'pass').length
  const failedChecks = checks.length - passCount

  const bronzeTables = (cat?.tables ?? []).filter((t) => t.layer === 'bronze')
  const silverTables = (cat?.tables ?? []).filter((t) => t.layer === 'silver')
  const goldTables = (cat?.tables ?? []).filter((t) => t.layer === 'gold')
  const pubTables = (cat?.tables ?? []).filter((t) => t.layer === 'published')
  const canonicalTable = silverTables.find(
    (t) => t.name === 'int_canonical_jobs',
  )
  const dimOrgTable = goldTables.find((t) => t.name === 'dim_organisation')
  const dimJobTable = goldTables.find((t) => t.name === 'dim_job')

  const stages: {
    id: PipelineStageId
    label: string
    metric: string
  }[] = [
    {
      id: 'sources',
      label: l('Sources', 'Källor'),
      metric: c ? `${c.sources.length} ${l('feeds', 'flöden')}` : unknown(),
    },
    {
      id: 'bronze',
      label: 'Bronze',
      metric: `${bronzeTables.length} ${l('models', 'modeller')}`,
    },
    {
      id: 'silver',
      label: 'Silver',
      metric: `${silverTables.length} ${l('models', 'modeller')}`,
    },
    {
      id: 'gold',
      label: 'Gold',
      metric: `${goldTables.length} ${l('models', 'modeller')}`,
    },
    {
      id: 'publication',
      label: l('Publication', 'Publicering'),
      metric: `${pubTables.length} ${l('contracts', 'kontrakt')}`,
    },
    {
      id: 'jobbricks',
      label: 'jobBricks',
      metric: c ? `${fmt(c.open_jobs)} ${l('open', 'öppna')}` : unknown(),
    },
  ]

  const attentionCount = issues.length + (c?.ats.failed ? 1 : 0)

  return (
    <>
      <h1>
        {l(
          'Explore the data behind jobBricks',
          'Utforska datan bakom jobBricks',
        )}
      </h1>
      <p className="dp-lead">
        {l(
          'Select a pipeline stage to inspect models, row counts, and quality checks from raw ingestion to published vacancies.',
          'Välj ett steg i pipelinen för att granska modeller, radantal och kvalitetskontroller från rådata till publicerade jobb.',
        )}
      </p>

      <div
        className="dp-kpi-strip"
        aria-label={l('Key operational indicators', 'Viktiga nyckeltal')}
      >
        <div className="dp-kpi">
          <span className="dp-kpi-val">{c ? fmt(c.open_jobs) : unknown()}</span>
          <span className="dp-kpi-label">
            {l('Unique open IT jobs', 'Unika öppna IT-jobb')}
            {prior != null && c && (
              <small>
                {c.open_jobs >= prior ? '+' : ''}
                {fmt(c.open_jobs - prior)} {l('since prev', 'sedan föreg')}
              </small>
            )}
          </span>
        </div>
        <div className="dp-kpi">
          <span className="dp-kpi-val">{c ? fmt(c.employers) : unknown()}</span>
          <span className="dp-kpi-label">
            {l('Identified employers', 'Identifierade arbetsgivare')}
            {c && (
              <small>
                {c.sources.length}{' '}
                {l('active job sources', 'aktiva jobbkällor')}
              </small>
            )}
          </span>
        </div>
        <div className="dp-kpi">
          <span
            className={failedChecks > 0 ? 'dp-kpi-val dp-bad' : 'dp-kpi-val'}
          >
            {checks.length ? `${passCount} / ${checks.length}` : unknown()}
          </span>
          <span className="dp-kpi-label">
            {l('dbt quality checks', 'dbt-kvalitetskontroller')}
            <small>
              <button onClick={() => go({ view: 'quality' })}>
                {failedChecks > 0
                  ? l(`${failedChecks} failing →`, `${failedChecks} fel →`)
                  : l('View checks →', 'Visa kontroller →')}
              </button>
            </small>
          </span>
        </div>
        <div className="dp-kpi">
          <span
            className={attentionCount > 0 ? 'dp-kpi-val dp-bad' : 'dp-kpi-val'}
          >
            {c?.ats.failed
              ? `${fmt(c.ats.failed)} ${l('ATS', 'ATS')}`
              : issues.length > 0
                ? String(issues.length)
                : l('0', '0')}
          </span>
          <span className="dp-kpi-label">
            {l('Sources needing attention', 'Källor som kräver åtgärd')}
            <small>
              <button onClick={() => go({ view: 'sources' })}>
                {c?.ats.failed
                  ? l(
                      `${fmt(c.ats.verified)} OK · ${fmt(c.ats.failed)} failed →`,
                      `${fmt(c.ats.verified)} OK · ${fmt(c.ats.failed)} fel →`,
                    )
                  : l('Inspect sources →', 'Granska källor →')}
              </button>
            </small>
          </span>
        </div>
      </div>

      <section
        className="dp-pipeline"
        aria-label={l('Interactive data pipeline', 'Interaktiv datapipeline')}
      >
        <div className="dp-pipe-bar" role="tablist">
          {stages.map((st) => (
            <button
              key={st.id}
              type="button"
              role="tab"
              aria-selected={stage === st.id}
              className={
                stage === st.id ? 'dp-pipe-stage is-active' : 'dp-pipe-stage'
              }
              onClick={() => setStage(st.id)}
            >
              <span className="dp-pipe-name">{st.label}</span>
              <span className="dp-pipe-metric">{st.metric}</span>
            </button>
          ))}
        </div>

        <div className="dp-pipe-panel" role="tabpanel">
          {stage === 'sources' && (
            <>
              <div className="dp-pipe-copy">
                <h3>{l('Source ingestion', 'Källinläsning')}</h3>
                <p>
                  {l(
                    'Scheduled GitHub Actions workflows collect Swedish Data/IT vacancies from Platsbanken JobStream, direct employer ATS boards, JobAd Links, and JSearch, alongside EU TED procurement awards and Bolagsverket/SCB company filings.',
                    'Schemalagda GitHub Actions-flöden samlar svenska Data/IT-annonser från Platsbanken JobStream, arbetsgivares karriärsidor (ATS), JobAd Links och JSearch tillsammans med offentliga upphandlingar och bolagsdata.',
                  )}
                </p>
                {c && (
                  <p className="dp-pipe-stats">
                    {c.sources
                      .map((s) => `${s.name}: ${fmt(s.jobs)}`)
                      .join(' · ')}
                  </p>
                )}
              </div>
              <div className="dp-pipe-actions">
                <button onClick={() => go({ view: 'sources' })}>
                  {l(
                    'Inspect sources & ATS health →',
                    'Granska källor & ATS-status →',
                  )}
                </button>
                <button onClick={() => go({ view: 'coverage' })}>
                  {l('Source coverage →', 'Källtäckning →')}
                </button>
              </div>
            </>
          )}

          {stage === 'bronze' && (
            <>
              <div className="dp-pipe-copy">
                <h3>
                  Bronze · {bronzeTables.length}{' '}
                  {l('staging models', 'staging-modeller')}
                </h3>
                <p>
                  {l(
                    'Raw source snapshots are validated against pre-write raw contracts (invalid payloads are quarantined rather than overwriting last-known-good snapshots) and exposed as typed DuckDB staging models.',
                    'Råa källfiler valideras mot rådatakontrakt (felaktiga filer sätts i karantän istället för att skriva över senaste fungerande snapshot) och exponeras som typade staging-modeller i DuckDB.',
                  )}
                </p>
                <div className="dp-pipe-models">
                  {bronzeTables.slice(0, 6).map((t) => (
                    <button
                      key={t.name}
                      onClick={() => go({ view: 'catalog', table: t.name })}
                    >
                      <code>{t.name}</code>
                    </button>
                  ))}
                </div>
              </div>
              <div className="dp-pipe-actions">
                <button
                  onClick={() =>
                    go({ view: 'catalog', layer: 'bronze', table: '' })
                  }
                >
                  {l(
                    'Browse all Bronze models →',
                    'Visa alla Bronze-modeller →',
                  )}
                </button>
              </div>
            </>
          )}

          {stage === 'silver' && (
            <>
              <div className="dp-pipe-copy">
                <h3>
                  Silver · {silverTables.length}{' '}
                  {l('intermediate models', 'mellanmodeller')}
                </h3>
                <p>
                  {l(
                    'Standardises locations, resolves employers to Swedish organisation numbers, deduplicates cross-source listings into canonical vacancies, and extracts occupations, seniority, and technologies.',
                    'Standardiserar orter, knyter arbetsgivare till organisationsnummer, deduplicerar annonser över källor till kanoniska jobb och extraherar yrkesroller, erfarenhetsnivå och tekniker.',
                  )}
                </p>
                {canonicalTable?.rows != null && (
                  <p className="dp-pipe-stats">
                    <code>int_canonical_jobs</code>: {fmt(canonicalTable.rows)}{' '}
                    {l(
                      'canonical historical & active vacancies',
                      'kanoniska historiska & aktiva jobb',
                    )}
                  </p>
                )}
                <div className="dp-pipe-models">
                  {silverTables.slice(0, 6).map((t) => (
                    <button
                      key={t.name}
                      onClick={() => go({ view: 'catalog', table: t.name })}
                    >
                      <code>{t.name}</code>
                    </button>
                  ))}
                </div>
              </div>
              <div className="dp-pipe-actions">
                <button
                  onClick={() =>
                    go({ view: 'catalog', layer: 'silver', table: '' })
                  }
                >
                  {l('Browse Silver models →', 'Visa Silver-modeller →')}
                </button>
                <button
                  onClick={() =>
                    go({ view: 'lineage', table: 'int_canonical_jobs' })
                  }
                >
                  {l('View canonical lineage →', 'Visa härkomst →')}
                </button>
              </div>
            </>
          )}

          {stage === 'gold' && (
            <>
              <div className="dp-pipe-copy">
                <h3>
                  Gold · {goldTables.length}{' '}
                  {l(
                    'dimensional & analytical models',
                    'dimensionella & analytiska modeller',
                  )}
                </h3>
                <p>
                  {l(
                    'Enforced dbt model contracts materialise canonical vacancy dimensions, employer profiles, lifecycle events, public procurement awards, and contract-to-job matches.',
                    'Framtvingade dbt-kontrakt materialiserar kanoniska jobbdimensioner, arbetsgivarprofiler, livscykelhändelser, upphandlingar och kontraktsmatchningar.',
                  )}
                </p>
                <p className="dp-pipe-stats">
                  {dimJobTable?.rows != null && (
                    <>
                      <code>dim_job</code>: {fmt(dimJobTable.rows)}
                    </>
                  )}
                  {dimOrgTable?.rows != null && (
                    <>
                      {' · '}
                      <code>dim_organisation</code>: {fmt(dimOrgTable.rows)}
                    </>
                  )}
                  {checks.length > 0 && (
                    <>
                      {' · '}
                      dbt: {passCount} / {checks.length} {l('pass', 'godkända')}
                    </>
                  )}
                </p>
              </div>
              <div className="dp-pipe-actions">
                <button
                  onClick={() =>
                    go({ view: 'catalog', layer: 'gold', table: '' })
                  }
                >
                  {l('Browse Gold models →', 'Visa Gold-modeller →')}
                </button>
                <button onClick={() => go({ view: 'quality' })}>
                  {l('Inspect dbt tests →', 'Granska dbt-tester →')}
                </button>
              </div>
            </>
          )}

          {stage === 'publication' && (
            <>
              <div className="dp-pipe-copy">
                <h3>
                  {l('Publication', 'Publicering')} · {pubTables.length}{' '}
                  {l('delivery contracts', 'leveranskontrakt')}
                </h3>
                <p>
                  {l(
                    'Validated static JSON artifacts are PII-checked, versioned, and published to Cloudflare R2 as read-only delivery snapshots. Private user data stays isolated in Cloudflare Workers + D1.',
                    'Validerade statiska JSON-artefakter PII-kontrolleras, versioneras och publiceras till Cloudflare R2 som skrivskyddade leveranssnapshots. Privat användardata hålls isolerad i Workers + D1.',
                  )}
                </p>
                <div className="dp-pipe-models">
                  {pubTables.map((t) => (
                    <button
                      key={t.name}
                      onClick={() => go({ view: 'catalog', table: t.name })}
                    >
                      <code>{t.name}</code>
                    </button>
                  ))}
                </div>
              </div>
              <div className="dp-pipe-actions">
                <button
                  onClick={() =>
                    go({ view: 'catalog', layer: 'published', table: '' })
                  }
                >
                  {l('Browse delivery contracts →', 'Visa leveranskontrakt →')}
                </button>
                <button onClick={() => go({ view: 'runs' })}>
                  {l('Pipeline runs →', 'Körhistorik →')}
                </button>
              </div>
            </>
          )}

          {stage === 'jobbricks' && (
            <>
              <div className="dp-pipe-copy">
                <h3>jobBricks</h3>
                <p>
                  {l(
                    'The public React application reads published R2 snapshots directly in the browser to power the interactive brick map, employer profiles, procurement tracking, and in-browser CV matching.',
                    'Den publika React-applikationen läser publicerade R2-snapshots direkt i webbläsaren för den interaktiva kartan, arbetsgivarprofiler, upphandlingar och CV-matchning lokalt i webbläsaren.',
                  )}
                </p>
                {c && (
                  <p className="dp-pipe-stats">
                    {fmt(c.open_jobs)} {l('open vacancies', 'öppna jobb')} ·{' '}
                    {fmt(c.employers)} {l('employers', 'arbetsgivare')} ·{' '}
                    {l('Latest observation', 'Senaste observation')}:{' '}
                    {date(cat?.last_ad_seen)}
                  </p>
                )}
              </div>
              <div className="dp-pipe-actions">
                <a href="#jobbricks">
                  {l('Open jobBricks →', 'Öppna jobBricks →')}
                </a>
                <button onClick={() => go({ view: 'occupations' })}>
                  {l('Occupational intelligence →', 'Yrkeskarta (ML) →')}
                </button>
              </div>
            </>
          )}
        </div>
      </section>

      <div className="dp-columns">
        <section>
          <h2>{l('Freshness', 'Aktualitet')}</h2>
          {clocks.map(([name, time, sla]) => {
            const age = syncAge(time, now)
            return (
              <div className="dp-line" key={name}>
                <span>
                  {name}
                  <small>
                    {age == null
                      ? '—'
                      : date(new Date(parseTimestamp(time)).toISOString())}
                  </small>
                </span>
                <span>
                  <Badge
                    value={
                      age == null || age < 0
                        ? 'unknown'
                        : age > sla
                          ? 'delayed'
                          : 'fresh'
                    }
                  />
                  <small>
                    {age != null && age >= 0 ? fmt(age) + ' h / ' : ''}
                    {sla} h
                  </small>
                </span>
              </div>
            )
          })}
          <button onClick={() => go({ view: 'runs' })}>
            {l('Pipeline runs', 'Körningar')} →
          </button>
        </section>

        <section>
          <h2>{l('Follow a vacancy', 'Följ en annons')}</h2>
          <p className="dp-follow-desc">
            {l(
              'Trace an advertisement from its observed source records through cross-source deduplication, skill extraction, and published delivery.',
              'Spåra en jobbannons från observerade källposter genom deduplicering, teknikextraktion och publicerad leverans.',
            )}
          </p>
          <form
            className="dp-follow-form"
            onSubmit={(e) => {
              e.preventDefault()
              const clean = traceId.trim()
              go(clean ? { view: 'inspect', id: clean } : { view: 'inspect' })
            }}
          >
            <input
              type="search"
              aria-label={l('Job advertisement ID', 'Annons-ID')}
              placeholder={l(
                'Enter job ID (e.g. 31856567)…',
                'Ange annons-ID (t.ex. 31856567)…',
              )}
              value={traceId}
              onChange={(e) => setTraceId(e.target.value)}
            />
            <button type="submit">
              {l('Trace vacancy →', 'Spåra annons →')}
            </button>
          </form>
          <div className="dp-follow-examples">
            <button onClick={() => go({ view: 'inspect' })}>
              {l('Open Record inspector →', 'Öppna Postgranskning →')}
            </button>
            <button
              onClick={() =>
                go({ view: 'lineage', table: 'int_canonical_jobs' })
              }
            >
              {l('Inspect model lineage →', 'Granska modellhärkomst →')}
            </button>
          </div>
          <p className="dp-follow-note">
            {l(
              'Provenance is reconstructed from published delivery artifacts and canonical match evidence; raw Bronze JSON payloads are not published publicly.',
              'Härkomst rekonstrueras från publicerade leveransartefakter och matchningsbevis; råa Bronze-JSON-filer publiceras inte öppet.',
            )}
          </p>
        </section>
      </div>
      {issues.length > 0 && (
        <section className="dp-issues">
          <h2>{l('Needs attention', 'Kräver uppmärksamhet')}</h2>
          {issues.map((s) => (
            <div key={s.key} className="dp-line">
              <button onClick={() => go({ view: 'sources', source: s.key })}>
                {s.title} · <Badge value={s.status} />
              </button>
              {s.run && (
                <button
                  onClick={() =>
                    go({
                      view: 'runs',
                      run: s.run!.id,
                      attempt: String(s.run!.attempt),
                      stage: s.stage!.step,
                    })
                  }
                >
                  {date(s.stage?.started_at)} →
                </button>
              )}
            </div>
          ))}
        </section>
      )}
      {cat && prev && (
        <section className="dp-changes">
          <h2>
            {l('Changes since', 'Ändringar sedan')} {date(prev.at)}
          </h2>
          {prior != null && c && (
            <p
              className={
                prior >= 100 && c.open_jobs < prior * 0.7 ? 'dp-bad' : ''
              }
            >
              {l('Open jobs', 'Öppna jobb')} {fmt(prior)} → {fmt(c.open_jobs)}
            </p>
          )}
          {prev.changes.map(([n, k, a, b]) => (
            <p key={n + k}>
              <button
                onClick={() =>
                  go({ view: 'catalog', table: n, tab: 'schema', column: k })
                }
              >
                {n}.{k} · {a} → {b}
              </button>
            </p>
          ))}
          {cat.tables.flatMap((t) =>
            Object.entries(cat.null_rates?.[t.name] ?? {}).map(([k, v]) => {
              const old = prev.null_rates?.[t.name]?.[k]
              return old != null &&
                v - old >= 0.2 &&
                Number(t.rows) >= 100 &&
                Number(prev.rows[t.name]) >= 100 ? (
                <p key={t.name + k}>
                  <button
                    onClick={() =>
                      go({
                        view: 'catalog',
                        table: t.name,
                        tab: 'schema',
                        column: k,
                      })
                    }
                  >
                    {t.name}.{k} · NULL {fmt(old * 100)}% → {fmt(v * 100)}% (≥20
                    pp, {l('profile', 'profil')})
                  </button>
                </p>
              ) : null
            }),
          )}
        </section>
      )}
    </>
  )
}
