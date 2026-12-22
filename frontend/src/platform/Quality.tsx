import { useState } from 'react'
import { l } from '../i18n'
import { Badge, Facts, Inspect, Models, Select, Missing } from './parts'
import {
  date,
  fmt,
  related,
  useFile,
  type Catalog,
  type Intelligence,
  type Navigate,
  type Run,
  type Test,
} from './model'
export function Quality({
  cat,
  go,
  params,
  runs,
  table,
  intelligenceUrl,
}: {
  cat: Catalog
  go: Navigate
  params: URLSearchParams
  runs: Run[]
  table?: string
  intelligenceUrl?: string
}) {
  const [monStatus, setMonStatus] = useState('')
  const [openMonId, setOpenMonId] = useState<string | null>(null)
  const [openBenchModel, setOpenBenchModel] = useState<string | null>(null)
  const intel = useFile<Intelligence>(
    !table && intelligenceUrl ? intelligenceUrl : '',
    (d) => d.schema === 1 && !!d.reconciliation && !!d.employer_coverage,
  )
  const get = (k: string) => params.get(k) || ''
  const set = (k: string) => (v: string) => go({ [k]: v, test: '' }, true)
  const ref = (r: Run) => r.id + '.' + r.attempt
  const run = runs.find((r) => ref(r) === get('run'))
  if (get('run') && !run)
    return (
      <>
        <Missing />
        <button onClick={() => set('run')('')}>
          {l('Catalog build', 'Katalogbygge')}
        </button>
      </>
    )
  const all: Test[] = run
    ? run.failures.map((t) => ({
        ...t,
        column: t.column ?? null,
        table: t.table ?? '',
        at: run.completed_at,
        failures: t.failures ?? null,
        description: '',
        severity: '',
      }))
    : cat.tests.filter((t) => !table || table === t.table)
  const model = (t: Test) => cat.tables.find((m) => m.name === t.table)
  const tests = all.filter(
    (t) =>
      (!get('check') || get('check') === t.status) &&
      (!get('severity') || t.severity === get('severity')) &&
      (!get('day') || t.at?.startsWith(get('day'))) &&
      (table ||
        ((!get('model') || get('model') === t.table) &&
          (!get('layer') || model(t)?.layer === get('layer')) &&
          (!get('filterSource') ||
            model(t)?.sources.includes(get('filterSource'))))),
  )
  const test = tests.find((t) => t.name === get('test'))
  const counts = run
    ? run.tests
    : tests.reduce<Record<string, number>>((acc, t) => {
        acc[t.status] = (acc[t.status] ?? 0) + 1
        return acc
      }, {})
  const skip = counts.skipped ?? counts.skip ?? 0
  const filter = (k: string, title: string, values: string[]) => (
    <Select title={title} options={values} value={get(k)} change={set(k)} />
  )
  return (
    <>
      {!table && <h1>{l('Data quality', 'Datakvalitet')}</h1>}
      {!table &&
        intel?.statistical_monitors &&
        intel.statistical_monitors.checks.length > 0 &&
        (() => {
          const sm = intel.statistical_monitors
          const shownChecks = sm.checks.filter(
            (c) => !monStatus || c.status === monStatus,
          )
          const activeMon = sm.checks.find((c) => c.id === openMonId)
          return (
            <>
              <h2>
                {l(
                  'Statistical quality monitors',
                  'Statistiska kvalitetsövervakare',
                )}
              </h2>
              <div className="dp-tools">
                {(
                  ['ok', 'warn', 'critical', 'insufficient_history'] as const
                ).map((st) => (
                  <span key={st}>
                    <Badge value={st} /> {sm.summary[st] ?? 0}
                  </span>
                ))}
                <Select
                  title={l('All monitor statuses', 'Alla övervakningsstatusar')}
                  options={['ok', 'warn', 'critical', 'insufficient_history']}
                  value={monStatus}
                  change={setMonStatus}
                />
              </div>
              <div className="dp-scroll">
                <table>
                  <thead>
                    <tr>
                      <th>{l('Status', 'Status')}</th>
                      <th>{l('Metric', 'Mått')}</th>
                      <th>{l('Observed', 'Observerat')}</th>
                      <th>{l('Expected range', 'Förväntat intervall')}</th>
                      <th>{l('Method', 'Metod')}</th>
                      <th>{l('History', 'Historik')}</th>
                    </tr>
                  </thead>
                  <tbody>
                    {shownChecks.map((c) => (
                      <tr key={c.id} onClick={() => setOpenMonId(c.id)}>
                        <td>
                          <Badge value={c.status} />
                        </td>
                        <td>
                          <button type="button">{c.metric}</button>
                        </td>
                        <td>
                          {c.observed != null
                            ? `${fmt(c.observed)}${c.unit === '%' ? '%' : ''}`
                            : '—'}
                        </td>
                        <td>
                          {c.expected_low != null && c.expected_high != null
                            ? `${fmt(c.expected_low)} – ${fmt(c.expected_high)}`
                            : '—'}
                        </td>
                        <td>
                          <code>{c.method}</code>
                        </td>
                        <td>
                          {c.history_count}
                          {c.min_history ? ` / ${c.min_history}` : ''}
                        </td>
                      </tr>
                    ))}
                  </tbody>
                </table>
              </div>
              {activeMon && (
                <Inspect
                  title={activeMon.metric}
                  close={() => setOpenMonId(null)}
                >
                  <Badge value={activeMon.status} />
                  {activeMon.note && <p>{activeMon.note}</p>}
                  <Facts
                    items={{
                      [l('Metric ID', 'Mått-ID')]: activeMon.id,
                      [l('Domain', 'Domän')]: activeMon.domain ?? '—',
                      [l('Observed', 'Observerat')]: activeMon.observed,
                      [l('Unit', 'Enhet')]: activeMon.unit ?? '—',
                      [l('Expected low', 'Förväntat min')]:
                        activeMon.expected_low,
                      [l('Expected high', 'Förväntat max')]:
                        activeMon.expected_high,
                      [l('Detection method', 'Metod')]: activeMon.method,
                      [l('Prior observations', 'Historiska körningar')]:
                        activeMon.history_count,
                    }}
                  />
                </Inspect>
              )}
            </>
          )
        })()}
      {!table &&
        intel?.classification_quality &&
        (() => {
          const cq = intel.classification_quality
          const bench = cq.benchmark
          const benchEntries = bench ? Object.entries(bench.models) : []
          const activeBench =
            openBenchModel && bench?.models[openBenchModel]
              ? bench.models[openBenchModel]
              : null
          return (
            <>
              <h2>{l('Classification quality', 'Klassificeringskvalitet')}</h2>
              <Facts
                items={{
                  [l('Classifier version', 'Klassificeringsversion')]:
                    cq.classifier_version,
                  [l('Taxonomy skills', 'Tekniktaxonomi')]:
                    cq.taxonomy_skill_count,
                  [l('Role classified', 'Roll klassificerad')]:
                    `${cq.overview.role_classified_pct}%`,
                  [l('ML fallback share', 'ML-fallback-andel')]:
                    `${cq.overview.role_ml_fallback_pct}%`,
                  [l('Seniority classified', 'Senioritet klassificerad')]:
                    `${cq.overview.seniority_classified_pct}%`,
                  [l('Work mode classified', 'Arbetsform klassificerad')]:
                    `${cq.overview.work_mode_classified_pct}%`,
                }}
              />
              {cq.by_source.length > 0 && (
                <div className="dp-scroll">
                  <table>
                    <thead>
                      <tr>
                        <th>{l('Source', 'Källa')}</th>
                        <th>{l('Active ads', 'Aktiva annonser')}</th>
                        <th>{l('Full text', 'Fulltext')}</th>
                        <th>{l('Role', 'Roll')}</th>
                        <th>{l('ML fallback', 'ML-fallback')}</th>
                        <th>{l('Seniority', 'Senioritet')}</th>
                        <th>{l('Work mode', 'Arbetsform')}</th>
                      </tr>
                    </thead>
                    <tbody>
                      {cq.by_source.map((s) => (
                        <tr key={s.source}>
                          <td>
                            <code>{s.source}</code>
                          </td>
                          <td>{fmt(s.active_ads)}</td>
                          <td>{s.full_text_pct}%</td>
                          <td>{s.role_pct}%</td>
                          <td>{s.ml_fallback_pct}%</td>
                          <td>{s.seniority_pct}%</td>
                          <td>{s.work_mode_pct}%</td>
                        </tr>
                      ))}
                    </tbody>
                  </table>
                </div>
              )}
              {bench && benchEntries.length > 0 && (
                <>
                  <h3>
                    {l(
                      'Offline role benchmark (employer-disjoint SSYK proxy)',
                      'Offline-benchmark för roller (arbetsgivarseparerad SSYK-proxy)',
                    )}
                  </h3>
                  <p>
                    {l(
                      `GroupShuffleSplit by organisation_number: ${fmt(bench.train_rows)} train (${fmt(bench.train_orgs)} orgs) vs ${fmt(bench.test_rows)} test (${fmt(bench.test_orgs)} orgs, overlap ${bench.employer_overlap}). Proxy-label agreement is distinct from human-verified ground truth.`,
                      `GroupShuffleSplit per organisation_number: ${fmt(bench.train_rows)} träning (${fmt(bench.train_orgs)} org) mot ${fmt(bench.test_rows)} test (${fmt(bench.test_orgs)} org, överlapp ${bench.employer_overlap}). Proxy-etikettöverensstämmelse skiljer sig från manuellt verifierad sanning.`,
                    )}
                  </p>
                  <div className="dp-scroll">
                    <table>
                      <thead>
                        <tr>
                          <th>{l('Model', 'Modell')}</th>
                          <th>{l('Coverage', 'Täckning')}</th>
                          <th>{l('Accuracy', 'Träffsäkerhet')}</th>
                          <th>{l('Macro F1', 'Makro-F1')}</th>
                          <th>
                            {l('Fallback accuracy', 'Fallback-träffsäkerhet')}
                          </th>
                        </tr>
                      </thead>
                      <tbody>
                        {benchEntries.map(([name, m]) => (
                          <tr
                            key={name}
                            onClick={() => setOpenBenchModel(name)}
                          >
                            <td>
                              <button type="button">
                                <code>{name}</code>
                              </button>
                            </td>
                            <td>{m.coverage_pct}%</td>
                            <td>{m.accuracy_pct}%</td>
                            <td>{m.f1_macro_pct}%</td>
                            <td>
                              {m.fallback_accuracy_pct != null
                                ? `${m.fallback_accuracy_pct}% (n=${fmt(m.fallback_count ?? 0)})`
                                : '—'}
                            </td>
                          </tr>
                        ))}
                      </tbody>
                    </table>
                  </div>
                  {openBenchModel && activeBench && (
                    <Inspect
                      title={openBenchModel}
                      close={() => setOpenBenchModel(null)}
                    >
                      <Badge value="ok" />
                      <Facts
                        items={{
                          [l('Split', 'Uppdelning')]: bench.split,
                          [l('Label type', 'Etikettyp')]: bench.label_type,
                          [l('Confidence threshold', 'Konfidenströskel')]:
                            bench.threshold,
                          [l('Employer overlap', 'Arbetsgivaröverlapp')]:
                            bench.employer_overlap,
                          [l('Coverage', 'Täckning')]:
                            `${activeBench.coverage_pct}%`,
                          [l('Accuracy', 'Träffsäkerhet')]:
                            `${activeBench.accuracy_pct}%`,
                          [l('Macro precision', 'Makro-precision')]:
                            `${activeBench.precision_macro_pct}%`,
                          [l('Macro recall', 'Makro-recall')]:
                            `${activeBench.recall_macro_pct}%`,
                          [l('Macro F1', 'Makro-F1')]:
                            `${activeBench.f1_macro_pct}%`,
                        }}
                      />
                    </Inspect>
                  )}
                </>
              )}
            </>
          )
        })()}
      {!table &&
        (intel?.contract_coverage ||
          intel?.schema_drift ||
          intel?.quarantine_summary) && (
          <>
            <h2>
              {l(
                'Medallion contracts, schema drift & quarantine',
                'Medallion-kontrakt, schemaavvikelse & karantän',
              )}
            </h2>
            <Facts
              items={{
                [l('Schema drift', 'Schemaavvikelse')]: intel.schema_drift ? (
                  <Badge value={intel.schema_drift.status} />
                ) : (
                  '—'
                ),
                [l('Breaking / additive changes', 'Brytande / additiva')]:
                  intel.schema_drift
                    ? `${intel.schema_drift.breaking_count} / ${intel.schema_drift.additive_count}`
                    : '—',
                [l('Quarantined (24h / total)', 'Karantän (24h / totalt)')]:
                  intel.quarantine_summary
                    ? `${fmt(intel.quarantine_summary.last_24h)} / ${fmt(intel.quarantine_summary.total_quarantined)}`
                    : '—',
                [l(
                  'Tests pass / fail / not evaluated',
                  'Tester ok / fel / ej körda',
                )]: intel.contract_coverage?.tests
                  ? `${fmt(intel.contract_coverage.tests.pass)} / ${fmt(intel.contract_coverage.tests.fail + intel.contract_coverage.tests.error)} / ${fmt(intel.contract_coverage.tests.not_evaluated)}`
                  : '—',
              }}
            />
            {intel.contract_coverage &&
              intel.contract_coverage.by_layer.length > 0 && (
                <div className="dp-scroll">
                  <table>
                    <thead>
                      <tr>
                        <th>{l('Layer', 'Lager')}</th>
                        <th>{l('Models', 'Modeller')}</th>
                        <th>{l('Enforced contracts', 'Tvingande kontrakt')}</th>
                        <th>{l('Typed cols', 'Typade kolumner')}</th>
                        <th>{l('Key tests', 'Nyckeltester')}</th>
                        <th>{l('Rel tests', 'Relationstester')}</th>
                      </tr>
                    </thead>
                    <tbody>
                      {intel.contract_coverage.by_layer.map((row) => (
                        <tr key={row.layer}>
                          <td>
                            <code>{row.layer}</code>
                          </td>
                          <td>{fmt(row.models)}</td>
                          <td>
                            {fmt(row.enforced_contracts)} / {fmt(row.models)}
                          </td>
                          <td>
                            {fmt(row.columns_typed)} /{' '}
                            {fmt(row.columns_physical)}
                          </td>
                          <td>{fmt(row.models_with_key_tests)}</td>
                          <td>{fmt(row.models_with_relationship_tests)}</td>
                        </tr>
                      ))}
                    </tbody>
                  </table>
                </div>
              )}
            {intel.layer_reconciliation &&
              intel.layer_reconciliation.stages.length > 0 && (
                <div className="dp-scroll">
                  <table>
                    <thead>
                      <tr>
                        <th>{l('Layer', 'Lager')}</th>
                        <th>{l('Relation', 'Relation')}</th>
                        <th>{l('Grain', 'Granularitet')}</th>
                        <th>{l('Rows', 'Rader')}</th>
                      </tr>
                    </thead>
                    <tbody>
                      {intel.layer_reconciliation.stages.map((st) => (
                        <tr key={`${st.layer}-${st.relation}`}>
                          <td>
                            <code>{st.layer}</code>
                          </td>
                          <td>
                            <code>{st.relation}</code>
                          </td>
                          <td>{st.grain}</td>
                          <td>{st.rows != null ? fmt(st.rows) : '—'}</td>
                        </tr>
                      ))}
                    </tbody>
                  </table>
                </div>
              )}
          </>
        )}
      {!table &&
        (intel?.statistical_monitors || intel?.classification_quality) && (
          <h2>
            {l('dbt contract & schema tests', 'dbt-kontrakt & schematester')}
          </h2>
        )}
      <div className="dp-tools">
        {!table && (
          <>
            {filter('run', l('Catalog build', 'Katalogbygge'), runs.map(ref))}
            {filter(
              'model',
              l('All tables', 'Alla tabeller'),
              all.map((t) => t.table),
            )}
            {filter(
              'layer',
              l('All layers', 'Alla lager'),
              cat.tables.map((t) => t.layer),
            )}
            {filter(
              'filterSource',
              l('All sources', 'Alla källor'),
              cat.tables.flatMap((t) => t.sources),
            )}
          </>
        )}
        {filter(
          'check',
          'Status',
          all.map((t) => t.status),
        )}
        {filter(
          'severity',
          l('Severity', 'Allvarlighetsgrad'),
          all.map((t) => t.severity),
        )}
        {filter(
          'day',
          l('Date', 'Datum'),
          all.map((t) => t.at?.slice(0, 10) ?? ''),
        )}
      </div>
      {run && (
        <p>
          {l(
            'Run totals. Only recorded issues are listed.',
            'Körningens totalsiffror. Endast registrerade avvikelser listas.',
          )}
        </p>
      )}
      {Object.keys(counts).length > 0 ? (
        <div className="dp-tools">
          <strong>
            {Object.values(counts).reduce((a, b) => a + b, 0) - skip}{' '}
            {l('executed', 'körda')}
          </strong>
          {Object.entries(counts).map(([k, v]) => (
            <span key={k}>
              <Badge value={k} /> {v}
            </span>
          ))}
        </div>
      ) : (
        <Missing />
      )}
      {tests.length > 0 && (
        <div className="dp-scroll">
          <table>
            <thead>
              <tr>
                <th>Status</th>
                <th>{l('Model', 'Modell')}</th>
                <th>Test</th>
                <th>{l('Failures', 'Fel')}</th>
              </tr>
            </thead>
            <tbody>
              {tests.map((t) => (
                <tr key={t.name} onClick={() => go({ test: t.name })}>
                  <td>
                    <Badge value={t.status} />
                  </td>
                  <td>{t.table}</td>
                  <td>
                    <button>{t.name}</button>
                  </td>
                  <td>{t.failures ?? '—'}</td>
                </tr>
              ))}
            </tbody>
          </table>
        </div>
      )}
      {test && (
        <Inspect title={test.name} close={() => go({ test: '' }, true)}>
          <Badge value={test.status} />
          <p>{test.description}</p>
          <Facts
            items={{
              [l('Column', 'Kolumn')]: test.column,
              [l('Failures', 'Fel')]: test.failures,
              [l('Severity', 'Allvarlighetsgrad')]: test.severity,
              UTC: date(test.at),
            }}
          />
          <Models
            names={test.dependencies ?? (test.table ? [test.table] : [])}
            go={go}
          />
          <h3>{l('Downstream impact', 'Berörda modeller')}</h3>
          <Models names={related(cat.tables, test.table, false)} go={go} />
          {test.failures != null && test.failures > 0 && (
            <p>
              {l(
                'Failure rows are not published.',
                'Felrader publiceras inte.',
              )}
            </p>
          )}
        </Inspect>
      )}
    </>
  )
}
