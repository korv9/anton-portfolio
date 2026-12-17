import { useState } from 'react'
import { l } from '../i18n'
import { Badge, Copy, Facts, Inspect, Missing, Models, Select } from './parts'
import {
  date,
  fmt,
  folder,
  quality,
  repo,
  useFile,
  type Catalog,
  type Detail,
  type Navigate,
  type Table,
} from './model'
import { Quality } from './Quality'
import Lineage from './Lineage'

function Grid({
  detail,
  table,
  go,
  params,
}: {
  detail: Detail
  table: Table
  go: Navigate
  params: URLSearchParams
}) {
  const [hidden, hide] = useState<string[]>([])
  const [sort, order] = useState({ key: '', direction: 1 })
  const [index, select] = useState<number>()
  const [page, setPage] = useState(0)
  const q = params.get('find') ?? '',
    field = params.get('field') ?? ''
  const columns = Object.keys(detail.sample[0] ?? {})
  const visible = columns.filter((k) => !hidden.includes(k))
  const rows = detail.sample.filter((r) =>
    (field ? [field] : visible).some((k) =>
      (r[k] == null ? 'NULL' : fmt(r[k]))
        .toLowerCase()
        .includes(q.toLowerCase()),
    ),
  )
  if (sort.key)
    rows.sort((a, b) => {
      const x = a[sort.key],
        y = b[sort.key]
      return (
        sort.direction *
        (typeof x === 'number' && typeof y === 'number'
          ? x - y
          : fmt(x).localeCompare(fmt(y), undefined, { numeric: true }))
      )
    })
  const row = index == null ? undefined : detail.sample[index]
  const id =
    row?.canonical_job_id ?? row?.canonical_id ?? row?.job_id ?? row?.ad_id
  if (!columns.length) return <Missing />
  const start =
    Math.min(page, Math.max(0, Math.ceil(rows.length / 12) - 1)) * 12
  return (
    <>
      <p>
        {l('Sample only', 'Endast urval')} · {fmt(rows.length)} /{' '}
        {detail.sample.length} · {l('Table rows', 'Tabellrader')}{' '}
        {fmt(table.rows)} ·{' '}
        {detail.method === 'open_first'
          ? l(
              'Open first within the profile, by ID',
              'Öppna först inom profilen, efter ID',
            )
          : l('First permitted rows', 'Första tillåtna raderna')}
      </p>
      <div className="dp-tools">
        <input
          type="search"
          aria-label={l('Search sample', 'Sök i urval')}
          placeholder={l('Search sample or NULL', 'Sök i urval eller NULL')}
          value={q}
          onChange={(e) => {
            go({ find: e.target.value }, true)
            setPage(0)
          }}
        />
        <Select
          title={l('Visible columns', 'Synliga kolumner')}
          options={visible}
          value={field}
          change={(field) => {
            go({ field }, true)
            setPage(0)
          }}
        />
        <details>
          <summary>
            {l('Columns', 'Kolumner')} ({visible.length})
          </summary>
          {columns.map((k) => (
            <label key={k}>
              <input
                type="checkbox"
                checked={visible.includes(k)}
                disabled={visible.length === 1 && visible.includes(k)}
                onChange={() => {
                  if (k === field) go({ field: '' }, true)
                  hide(
                    hidden.includes(k)
                      ? hidden.filter((x) => x !== k)
                      : [...hidden, k],
                  )
                }}
              />
              {k}
            </label>
          ))}
        </details>
      </div>
      <div className="dp-scroll" tabIndex={0}>
        <table>
          <thead>
            <tr>
              <th>#</th>
              {visible.map((k) => (
                <th
                  key={k}
                  aria-sort={
                    sort.key !== k
                      ? 'none'
                      : sort.direction === 1
                        ? 'ascending'
                        : 'descending'
                  }
                >
                  <button
                    onClick={() =>
                      order({
                        key: k,
                        direction: sort.key === k ? -sort.direction : 1,
                      })
                    }
                  >
                    {k}{' '}
                    {sort.key === k ? (sort.direction === 1 ? '↑' : '↓') : '↕'}
                  </button>
                </th>
              ))}
            </tr>
          </thead>
          <tbody>
            {rows.slice(start, start + 12).map((r, i) => (
              <tr key={i} onClick={() => select(detail.sample.indexOf(r))}>
                <td>
                  <button>{start + i + 1} ↗</button>
                </td>
                {visible.map((k) => (
                  <td key={k}>
                    {r[k] == null ? <em>NULL</em> : <code>{fmt(r[k])}</code>}
                  </td>
                ))}
              </tr>
            ))}
          </tbody>
        </table>
      </div>
      <div className="dp-tools">
        <button disabled={!start} onClick={() => setPage(start / 12 - 1)}>
          ← {l('Previous', 'Föregående')}
        </button>
        {rows.length ? start + 1 : 0}–{Math.min(rows.length, start + 12)} /{' '}
        {rows.length}
        <button
          disabled={start + 12 >= rows.length}
          onClick={() => setPage(start / 12 + 1)}
        >
          {l('Next', 'Nästa')} →
        </button>
      </div>
      {row && (
        <Inspect title={table.name} close={() => select(undefined)}>
          {id != null && (
            <button onClick={() => go({ view: 'inspect', id: String(id) })}>
              {l('Follow this record', 'Följ posten')} →
            </button>
          )}
          <Facts items={row} />
          <pre>{JSON.stringify(row, null, 2)}</pre>
          <Copy value={JSON.stringify(row, null, 2)} />
        </Inspect>
      )}
    </>
  )
}

export default function CatalogView({
  cat,
  table,
  params,
  go,
  filtered,
}: {
  cat: Catalog
  table?: Table
  params: URLSearchParams
  go: Navigate
  filtered: Table[]
}) {
  const tab = params.get('tab') || 'overview'
  const d = useFile<Detail>(
    table && table.layer !== 'published' && ['schema', 'sample'].includes(tab)
      ? folder(cat) + 'details/' + encodeURIComponent(table.name) + '.json'
      : '',
    (v) => v.dataset === cat.dataset,
  )
  const name = table?.name
  const tests = cat.tests.filter((t) => t.table === name)
  const col = table?.columns.find((c) => c.name === params.get('column'))
  const profile = col && d?.profiles[col.name]
  const { frequencies, ...stats } = profile ?? {}
  const source = table?.path && (
    <a
      href={
        repo +
        '/blob/' +
        (cat.commit || 'main') +
        '/' +
        (table.path.startsWith('platform/') ? '' : 'platform/') +
        table.path +
        (col?.null_line ? `#L${col.null_line}` : '')
      }
      target="_blank"
      rel="noreferrer"
    >
      {l('Model code', 'Modellkod')} ↗
    </a>
  )
  if (!table)
    return (
      <>
        <h1>
          {l('Catalog', 'Katalog')} · {filtered.length}
        </h1>
        <div className="dp-scroll">
          <table>
            <thead>
              <tr>
                <th>{l('Table', 'Tabell')}</th>
                <th>{l('Layer', 'Lager')}</th>
                <th>{l('Rows', 'Rader')}</th>
                <th>{l('Columns', 'Kolumner')}</th>
                <th>Test</th>
                <th>{l('Highest NULL in profile', 'Högst NULL i profil')}</th>
              </tr>
            </thead>
            <tbody>
              {filtered.map((t) => {
                const rates = Object.entries(
                  cat.null_rates?.[t.name] ?? {},
                ).sort((a, b) => b[1] - a[1])[0]
                return (
                  <tr key={t.name}>
                    <td>
                      <button onClick={() => go({ table: t.name })}>
                        <code>{t.name}</code>
                      </button>
                    </td>
                    <td>{t.layer}</td>
                    <td>{fmt(t.rows)}</td>
                    <td>{t.columns.length}</td>
                    <td>
                      <Badge
                        value={quality(
                          cat.tests.filter((x) => x.table === t.name),
                        )}
                      />
                    </td>
                    <td>
                      {rates ? (
                        <button
                          onClick={() =>
                            go({
                              table: t.name,
                              tab: 'schema',
                              column: rates[0],
                            })
                          }
                        >
                          {rates[0]} · {fmt(rates[1] * 100)}%
                        </button>
                      ) : (
                        '—'
                      )}
                    </td>
                  </tr>
                )
              })}
            </tbody>
          </table>
        </div>
      </>
    )
  const tabs = {
    overview: l('Overview', 'Översikt'),
    sample: l('Sample data', 'Urval'),
    schema: 'Schema',
    quality: l('Quality', 'Kvalitet'),
    lineage: l('Lineage', 'Dataflöde'),
    history: l('History', 'Historik'),
  }
  const impact = cat.tables
    .filter((t) => t.upstream.includes(table.name))
    .map((t) => t.name)
  return (
    <>
      <div className="dp-tools">
        <button onClick={() => go({ table: '' })}>
          {l('Catalog', 'Katalog')}
        </button>{' '}
        / {table.schema}
      </div>
      <h1>{name}</h1>
      <div className="dp-tools">
        <Copy key={name} value={table.name} />
        {source}
        <small>
          {date(table.updated_at)} · {cat.dataset.slice(0, 12)}
        </small>
      </div>
      <nav className="dp-tabs">
        {Object.entries(tabs)
          .filter(
            ([k]) =>
              (table.layer !== 'published' ||
                !['sample', 'quality'].includes(k)) &&
              (k !== 'sample' || table.sample_rows !== 0),
          )
          .map(([k, v]) => (
            <button
              key={k}
              aria-pressed={tab === k}
              onClick={() => go({ tab: k, column: '', test: '', node: '' })}
            >
              {v}
            </button>
          ))}
      </nav>
      {tab === 'overview' && (
        <>
          <p>
            {table.description ||
              l('No description in the model.', 'Modellen saknar beskrivning.')}
          </p>
          <Facts
            items={{
              [l('Rows', 'Rader')]: table.rows,
              [l('Columns', 'Kolumner')]: table.columns.length,
              [l('Materialization', 'Materialisering')]: table.materialization,
              [l('Tested key candidates', 'Testade nyckelkandidater')]:
                table.columns
                  .filter((c) => c.key)
                  .map((c) => c.name)
                  .join(', ') || null,
              [l('Sources', 'Källor')]: table.sources.join(', ') || null,
              Tests: tests.length
                ? tests.filter((t) => t.status === 'pass').length +
                  ' / ' +
                  tests.length
                : null,
            }}
          />
          <h2>{l('Upstream', 'Indata')}</h2>
          <Models names={table.upstream} go={go} />
          <h2>{l('Downstream', 'Utdata')}</h2>
          <Models names={impact} go={go} />
        </>
      )}
      {tab === 'sample' &&
        (d ? (
          <Grid key={name} detail={d} table={table} go={go} params={params} />
        ) : (
          <Missing loading={d === undefined} />
        ))}
      {tab === 'schema' && (
        <>
          <p>
            {table.layer === 'published'
              ? l('Declared delivery fields', 'Deklarerade leveransfält')
              : d
                ? l('Profile rows', 'Profilrader') +
                  ' ' +
                  fmt(d.profile_rows) +
                  ' / ' +
                  fmt(table.rows)
                : l('Profile unavailable', 'Profil saknas')}{' '}
            ·{' '}
            {l(
              'First rows, distinct non-null values',
              'Första raderna, unika värden exklusive NULL',
            )}
          </p>
          <div className="dp-scroll">
            <table>
              <thead>
                <tr>
                  {[
                    l('Column', 'Kolumn'),
                    l('Type', 'Datatyp'),
                    l('Key', 'Nyckel'),
                    l('Nullable', 'Tillåter NULL'),
                    'NULL',
                    'NULL %',
                    l('Distinct', 'Unika'),
                    'Tests',
                    l('Description', 'Beskrivning'),
                  ].map((x) => (
                    <th key={x}>{x}</th>
                  ))}
                </tr>
              </thead>
              <tbody>
                {table.columns.map((c) => {
                  const p = d?.profiles[c.name],
                    checks = tests.filter((t) => t.column === c.name)
                  return (
                    <tr key={c.name}>
                      <td>
                        <button onClick={() => go({ column: c.name })}>
                          <code>{c.name}</code>
                        </button>
                      </td>
                      <td>{c.type}</td>
                      <td>{c.key ? 'UNIQUE ✓' : '—'}</td>
                      <td>{fmt(c.nullable)}</td>
                      <td>{fmt(p?.nulls)}</td>
                      <td>
                        {p && d?.profile_rows
                          ? fmt((100 * p.nulls) / d.profile_rows)
                          : '—'}
                      </td>
                      <td>{fmt(p?.distinct)}</td>
                      <td>
                        {checks.length} <Badge value={quality(checks)} />
                      </td>
                      <td>{c.description || '—'}</td>
                    </tr>
                  )
                })}
              </tbody>
            </table>
          </div>
          {col && (
            <Inspect title={col.name} close={() => go({ column: '' }, true)}>
              <p>
                {col.type} ·{' '}
                {col.description || l('No description', 'Ingen beskrivning')}
              </p>
              {col.null_line && (
                <p>
                  {l(
                    'This model explicitly selects NULL on line',
                    'Modellen sätter uttryckligen NULL på rad',
                  )}{' '}
                  {col.null_line}.
                </p>
              )}
              {source}
              {profile ? (
                <>
                  {d?.profile_rows != null && (
                    <p>
                      {table.rows != null && d.profile_rows < table.rows
                        ? l(
                            `Bounded profile (${fmt(d.profile_rows)} of ${fmt(table.rows)} rows)`,
                            `Begränsad profil (${fmt(d.profile_rows)} av ${fmt(table.rows)} rader)`,
                          )
                        : l(
                            `Full dataset (${fmt(d.profile_rows)} rows)`,
                            `Hela tabellen (${fmt(d.profile_rows)} rader)`,
                          )}
                    </p>
                  )}
                  <Facts
                    items={{
                      ...stats,
                      'NULL %': d?.profile_rows
                        ? (100 * profile.nulls) / d.profile_rows
                        : null,
                    }}
                  />
                  {frequencies?.map((f) => (
                    <div className="dp-bar" key={f.value}>
                      <span>{f.value}</span>
                      <meter
                        min={0}
                        max={d?.profile_rows || 1}
                        value={f.count}
                      />
                      {fmt(f.count)}
                    </div>
                  ))}
                  {d?.sample.some((r) => r[col.name] === null) && (
                    <button
                      onClick={() =>
                        go({
                          tab: 'sample',
                          column: '',
                          field: col.name,
                          find: 'NULL',
                        })
                      }
                    >
                      {l('Find NULL in sample', 'Hitta NULL i urvalet')} →
                    </button>
                  )}
                </>
              ) : (
                <Missing />
              )}
              <h3>Tests</h3>
              {tests
                .filter((t) => t.column === col.name)
                .map((t) => (
                  <p key={t.name}>
                    {t.name} <Badge value={t.status} />
                  </p>
                ))}
              <h3>{l('Upstream models', 'Indatamodeller')}</h3>
              <Models names={table.upstream} go={go} />
            </Inspect>
          )}
        </>
      )}
      {tab === 'quality' && (
        <Quality cat={cat} go={go} params={params} runs={[]} table={name} />
      )}
      {tab === 'lineage' && (
        <Lineage cat={cat} go={go} params={params} filtered={cat.tables} />
      )}
      {tab === 'history' && (
        <>
          {!cat.history?.length && <Missing />}
          {cat.history?.map((h) => (
            <section key={h.at}>
              <h3>
                {date(h.at)} · {h.release.slice(0, 10)}
              </h3>
              <p>
                {fmt(h.rows[table.name])} {l('rows', 'rader')}
              </p>
              {h.changes
                .filter((x) => x[0] === name)
                .map((x) => (
                  <p key={x[1]}>
                    {x[1]} · {x[2]} → {x[3]}
                  </p>
                ))}
              <h4>{l('Test outcomes', 'Testresultat')}</h4>
              {h.test_counts?.[table.name] ? (
                <Facts items={h.test_counts[table.name]} />
              ) : (
                <Missing />
              )}
              {h.null_rates[table.name] && (
                <details>
                  <summary>
                    {l('Profile NULL rates', 'Andel NULL i profilen')}
                  </summary>
                  <Facts
                    items={Object.fromEntries(
                      Object.entries(h.null_rates[table.name]).map(
                        ([field, rate]) => [
                          field,
                          (rate * 100).toFixed(2) + '%',
                        ],
                      ),
                    )}
                  />
                </details>
              )}
            </section>
          ))}
        </>
      )}
    </>
  )
}
