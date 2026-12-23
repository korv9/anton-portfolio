import { l } from '../i18n'
import { parseTimestamp, syncAge } from '../jobs/query'
import { Badge, Facts, Inspect, Models, Missing } from './parts'
import {
  date,
  fmt,
  problem,
  quality,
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

export function Overview(
  props: Ops & { published?: string; cursor?: string | null; now: Date },
) {
  const { cat, go, ingest, now } = props
  const c = cat?.coverage
  const subjects = ingest?.subjects
  const clocks: [string, string | undefined | null, number][] = [
    [
      l('Successful ingestion', 'Lyckad inläsning'),
      subjects?.job_assistant?.last_success_at ??
        (subjects?.job_assistant?.outcome === 'success'
          ? subjects.job_assistant.recorded_at
          : undefined),
      8,
    ],
    [l('Publication', 'Publicering'), props.published, 8],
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
  return (
    <>
      <h1>
        {l(
          'Explore the data behind jobBricks',
          'Utforska datan bakom jobBricks',
        )}
      </h1>
      <p>
        {l(
          'Follow a vacancy from the original source through matching and quality checks to publication.',
          'Följ en annons från källan genom matchning och kvalitetskontroller till publicering.',
        )}
      </p>
      <nav className="dp-flow">
        {[
          l('Sources', 'Källor'),
          'Bronze',
          'Silver',
          'Gold',
          l('Publication', 'Publicering'),
          'jobBricks',
        ].map((n, i) => (
          <span key={n}>
            {i > 0 && ' → '}
            {i === 5 ? (
              <a href="#jobbricks">{n}</a>
            ) : (
              <button
                onClick={() =>
                  go(
                    i === 0
                      ? { view: 'sources' }
                      : {
                          view: 'catalog',
                          layer: i === 4 ? 'published' : n.toLowerCase(),
                          table: '',
                          q: '',
                          filterSource: '',
                          quality: '',
                        },
                  )
                }
              >
                {n}
              </button>
            )}
          </span>
        ))}
      </nav>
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
          <h2>{l('Catalog snapshot', 'Katalogbild')}</h2>
          <Facts
            items={{
              [l('Unique open Data/IT jobs', 'Unika öppna Data/IT-jobb')]:
                c?.open_jobs,
              [l('Latest first observation', 'Senast upptäckta annons')]: date(
                cat?.last_ad_seen,
              ),
              [l('Identified employers', 'Identifierade arbetsgivare')]:
                c?.employers,
              [l('Contributing sources', 'Bidragande källor')]:
                c?.sources.length,
              [l('ATS boards reporting OK', 'ATS-sidor med status OK')]:
                c?.ats.verified,
              [l('ATS boards failed', 'ATS-sidor med fel')]: c?.ats.failed,
              [l('Models and contracts', 'Modeller och kontrakt')]:
                cat?.tables.length,
            }}
          />
          <button onClick={() => go({ view: 'quality' })}>
            dbt ·{' '}
            {checks.length
              ? checks.filter((t) => t.status === 'pass').length +
                ' / ' +
                checks.length
              : unknown()}{' '}
            <Badge value={quality(checks)} /> →
          </button>
        </section>
      </div>
      {issues.length > 0 && (
        <>
          <h2>{l('Investigate', 'Undersök')}</h2>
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
        </>
      )}
      {cat && prev && (
        <>
          <h2>
            {l('Changes since', 'Ändringar sedan')} {date(prev.at)}
          </h2>
          {prior != null && c && (
            <p
              className={
                prior >= 100 && c.open_jobs < prior * 0.7 ? 'dp-bad' : ''
              }
            >
              {l('Open jobs', 'Öppna jobb')} {fmt(prior)} → {fmt(c.open_jobs)} ·{' '}
              {l(
                'Alert above 30% loss from at least 100',
                'Varning vid mer än 30 % tapp från minst 100',
              )}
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
        </>
      )}
      <h2>{l('Record inspector', 'Postgranskning')}</h2>
      <button onClick={() => go({ view: 'inspect' })}>
        {l('Look up a job ID', 'Sök efter annons-ID')} →
      </button>
    </>
  )
}
