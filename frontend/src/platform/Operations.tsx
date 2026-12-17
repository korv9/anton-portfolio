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
  type Catalog,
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
export function Sources(props: Ops & { selected: string }) {
  const { cat, go } = props
  const rows = latest(props)
  const chosen = rows.find((s) => s.key === props.selected)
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
          'Latest recorded stage per source. Coverage counts open Data/IT jobs with active references in the catalog build. Exclusive jobs have only one contributing source.',
          'Senast registrerade steg per källa. Täckningen avser öppna Data/IT-jobb med aktiva referenser i katalogen. Exklusiva jobb har bara en källa.',
        )}
      </p>
      <div className="dp-scroll">
        <table>
          <thead>
            <tr>
              {[
                l('Source', 'Källa'),
                'Status',
                l('Last stage', 'Senaste steg'),
                l('Last success', 'Senast lyckad'),
                l('Jobs', 'Jobb'),
                l('Exclusive', 'Exklusiva'),
                l('Overlap', 'Överlapp'),
                l('Employers', 'Arbetsgivare'),
              ].map((n) => (
                <th key={n}>{n}</th>
              ))}
            </tr>
          </thead>
          <tbody>
            {rows.map((s) => (
              <tr key={s.key} onClick={() => go({ source: s.key })}>
                <td>
                  <button>{s.title} ↗</button>
                </td>
                <td>
                  <Badge value={s.status} />
                </td>
                <td>{date(s.stage?.started_at)}</td>
                <td>{date(s.stage?.last_success_at)}</td>
                <td>{fmt(s.contribution?.jobs)}</td>
                <td>{fmt(s.contribution?.exclusive)}</td>
                <td>{fmt(s.contribution?.overlap)}</td>
                <td>{fmt(s.contribution?.employers)}</td>
              </tr>
            ))}
          </tbody>
        </table>
      </div>
      {chosen && (
        <Inspect title={chosen.title} close={() => go({ source: '' }, true)}>
          <Badge value={chosen.status} />
          <p>
            {l('Workflow schedule', 'Körschema')} ·{' '}
            {chosen.core ? '07 */4 * * *' : '37 */6 * * *'} UTC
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
              [l('Last stage', 'Senaste steg')]: date(chosen.stage?.started_at),
              [l('Last successful collection', 'Senast lyckad hämtning')]: date(
                chosen.stage?.last_success_at,
              ),
              [l('Last file fetch', 'Senaste filhämtning')]: date(
                chosen.log?.fetched_at,
              ),
              ...chosen.stage?.metrics,
              [l('Evidence', 'Underlag')]: chosen.run
                ? 'GitHub Actions'
                : chosen.stage
                  ? 'gold.fact_source_run'
                  : null,
            }}
          />
          {chosen.key === 'job_ats' && (
            <>
              <h3>{l('Latest board snapshot', 'Senaste ATS-data')}</h3>
              {Object.keys(cat?.coverage?.ats ?? {}).length ? (
                <Facts items={cat!.coverage!.ats} />
              ) : (
                <Missing />
              )}
            </>
          )}
          <h3>
            {l(
              'Affected models by source group',
              'Berörda modeller per källgrupp',
            )}
          </h3>
          <Models names={impact} go={go} />
        </Inspect>
      )}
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
