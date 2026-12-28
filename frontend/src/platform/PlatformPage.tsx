import { lazy, useEffect, useState } from 'react'
import { deliveryState, fetchJson } from '../dataSource'
import { l } from '../i18n'
import type { Route } from '../router'
import { EditorialRail, RailOption, RailSection } from '../jobs/EditorialRail'
import { useAuth } from '../jobs/useAuth'
import Sections from '../jobs/Sections'
import type { RunStatus } from '../jobs/model'
import {
  base,
  date,
  folder,
  layers,
  local,
  navigate,
  quality,
  useFile,
  type Catalog,
  type Run,
} from './model'
import { Missing, Select } from './parts'
import { Overview, Sources, feed, type Ingestion } from './Operations'
import CatalogView from './CatalogView'
import { CoverageView } from './CoverageView'
import { Quality } from './Quality'
import { Runs } from './Runs'
import Lineage from './Lineage'
import '../jobs/job-map.css'
import './platform.css'

const RecordInspector = lazy(() =>
  import('./Record').then((x) => ({ default: x.RecordInspector })),
)
const OwnerDiagnostics = lazy(() =>
  import('./Record').then((x) => ({ default: x.OwnerDiagnostics })),
)
const OccupationalIntelligence = lazy(() =>
  import('./OccupationalIntelligence').then((x) => ({
    default: x.OccupationalIntelligence,
  })),
)

export default function PlatformPage({ route }: { route: Route }) {
  const params = route.params,
    go = navigate(params)
  const get = (k: string) => params.get(k) || ''
  const views: Record<string, string> = {
    overview: l('Overview', 'Översikt'),
    coverage: l('Coverage', 'Täckning'),
    catalog: l('Catalog', 'Katalog'),
    sources: l('Sources', 'Källor'),
    quality: l('Data quality', 'Datakvalitet'),
    occupations: l('Occupational intelligence', 'Yrkesintelligens'),
    runs: l('Pipeline runs', 'Körningar'),
    lineage: l('Lineage', 'Dataflöde'),
  }
  const view =
    Object.hasOwn(views, get('view')) || get('view') === 'inspect'
      ? get('view')
      : 'overview'
  const auth = useAuth()
  const [now, tick] = useState(new Date())
  const [snapshot, setSnapshot] = useState<{
    release: string
    published_at: string
  }>()
  const [status, setStatus] = useState<RunStatus>()
  const [refresh, reload] = useState(0)
  useEffect(() => {
    let alive = true
    deliveryState()
      .then((d) => {
        if (alive) setSnapshot(d.groups?.['job-assistant'])
      })
      .catch(() => {})
    fetchJson<RunStatus>('job-assistant/status.json')
      .then((s) => {
        if (alive) setStatus(s)
      })
      .catch(() => {})
    const timer = setInterval(() => tick(new Date()), 60000)
    return () => {
      alive = false
      clearInterval(timer)
    }
  }, [refresh])
  const cat = useFile<Catalog>(
    base + 'platform-catalog.json?v=' + refresh,
    (v) =>
      v.version === 1 &&
      Array.isArray(v.tables) &&
      Array.isArray(v.tests) &&
      /^[\w-]{1,80}$/.test(v.dataset),
  )
  const log = useFile<{ version: number; runs: Run[] }>(
    base + 'platform-runs.json?v=' + refresh,
    (v) => v.version === 1 && Array.isArray(v.runs),
  )
  const ingest = useFile<Ingestion>(
    base + 'ingestion.json?v=' + refresh,
    (v) => !!v.subjects,
  )
  const runs = log?.runs ?? []
  const current = !!cat?.release && cat.release === snapshot?.release
  const table = cat?.tables.find((t) => t.name === get('table'))
  const q = get('q').toLowerCase()
  const source = feed(get('filterSource'))
  const filtered =
    cat?.tables.filter(
      (t) =>
        (!q ||
          [t.name, ...t.columns.map((c) => c.name)].some((k) =>
            k.toLowerCase().includes(q),
          )) &&
        (!get('layer') || t.layer === get('layer')) &&
        (!source || t.sources.includes(source)) &&
        (!get('quality') ||
          quality(cat.tests.filter((x) => x.table === t.name)) ===
            get('quality')),
    ) ?? []
  const ops = { cat, runs, ingest, go }
  function filter(k: string, v: string) {
    go({ [k]: v, view: view === 'lineage' ? view : 'catalog', table: '' }, true)
  }
  return (
    <div className="dp">
      <EditorialRail
        title={l('Workspace', 'Arbetsyta')}
        ariaLabel="Data Platform"
        openLabel={l('Browse', 'Bläddra')}
        closeOnSelect
      >
        <div className="jm-ed-list">
          {Object.entries(views).map(([k, v]) => (
            <RailOption
              key={k}
              large
              active={view === k}
              onClick={() =>
                go({
                  view: k,
                  table: k === 'catalog' || k === 'lineage' ? get('table') : '',
                  layer: '',
                  q: '',
                  filterSource: '',
                  quality: '',
                  model: '',
                  check: '',
                  day: '',
                  severity: '',
                })
              }
            >
              {v}
            </RailOption>
          ))}
          <RailOption
            large
            active={view === 'inspect'}
            onClick={() => go({ view: 'inspect' })}
          >
            {l('Record inspector', 'Postgranskning')}
          </RailOption>
        </div>
        <RailSection title="jobBricks">
          <input
            type="search"
            aria-label={l(
              'Search tables and columns',
              'Sök tabeller och kolumner',
            )}
            placeholder={l('Tables or columns…', 'Tabeller eller kolumner…')}
            value={get('q')}
            onChange={(e) => filter('q', e.target.value)}
          />
          {cat && (
            <>
              <details className="dp-filters">
                <summary>
                  {l('Filters', 'Filter')} ·{' '}
                  {
                    [get('layer'), source, get('quality')].filter(Boolean)
                      .length
                  }
                </summary>
                <Select
                  title={l('All layers', 'Alla lager')}
                  value={get('layer')}
                  options={layers}
                  change={(v) => filter('layer', v)}
                />
                <Select
                  title={l('All sources', 'Alla källor')}
                  value={source}
                  options={cat.tables.flatMap((t) => t.sources)}
                  change={(v) => filter('filterSource', v)}
                />
                <Select
                  title={l('All test results', 'Alla testresultat')}
                  value={get('quality')}
                  options={['pass', 'fail', 'warn', 'unknown']}
                  change={(v) => filter('quality', v)}
                />
              </details>
              {layers.map((layer) => {
                const group = filtered.filter((t) => t.layer === layer)
                return group.length ? (
                  <details
                    key={layer + Boolean(q)}
                    open={
                      !!q || table?.layer === layer || get('layer') === layer
                    }
                  >
                    <summary>
                      {layer[0].toUpperCase() + layer.slice(1)}{' '}
                      <small>{group.length}</small>
                    </summary>
                    {group.map((t) => (
                      <RailOption
                        key={t.name}
                        large
                        active={table === t}
                        onClick={() =>
                          go({
                            view: view === 'lineage' ? view : 'catalog',
                            table: t.name,
                          })
                        }
                      >
                        <code>{t.name}</code>
                      </RailOption>
                    ))}
                  </details>
                ) : null
              })}
              {!filtered.length && (
                <p>{l('No matching models', 'Inga träffar')}</p>
              )}
            </>
          )}
        </RailSection>
      </EditorialRail>
      <article className="dp-main" key={view + get('table') + get('tab')}>
        {cat && !current && (
          <p className="dp-warning">
            {local && !cat.release
              ? l('Local build', 'Lokalt bygge')
              : snapshot
                ? l(
                    'Stale catalog · a different release is live',
                    'Inaktuell katalog · annan publicerad version',
                  )
                : l('Release match unverified', 'Version ej verifierad')}{' '}
            · {date(cat.generated_at)}
          </p>
        )}
        {cat === null && (
          <p role="status">
            {l(
              'Catalog unavailable. Run history is independent.',
              'Katalogen är inte tillgänglig. Körhistoriken hämtas separat.',
            )}{' '}
            <button onClick={() => reload((v) => v + 1)}>
              {l('Retry', 'Försök igen')}
            </button>
          </p>
        )}
        {view === 'overview' && (
          <Overview
            {...ops}
            now={now}
            cursor={status?.fetched_until}
            published={snapshot?.published_at}
          />
        )}
        {view === 'coverage' && (
          <CoverageView
            cat={cat}
            go={go}
            params={params}
            intelligenceUrl={
              cat && (current || (local && !cat.release))
                ? folder(cat) + 'intelligence.json'
                : undefined
            }
          />
        )}
        {view === 'sources' && (
          <Sources
            {...ops}
            selected={get('source')}
            intelligenceUrl={
              cat && (current || (local && !cat.release))
                ? folder(cat) + 'intelligence.json'
                : undefined
            }
          />
        )}
        {view === 'runs' && (
          <>
            <h1>{views.runs}</h1>
            {log ? (
              <Runs runs={runs} params={params} go={go} />
            ) : (
              <Missing loading={log === undefined} />
            )}
            {auth.user && <OwnerDiagnostics />}
            {status?.runs && (
              <details>
                <summary>
                  {l('Published history', 'Publicerad historik')}
                </summary>
                <Sections data={{ status }} />
              </details>
            )}
          </>
        )}
        {view === 'inspect' && (
          <RecordInspector
            key={get('id')}
            id={get('id')}
            signedIn={!!auth.user}
            evidenceUrl={
              cat && (current || (local && !cat.release))
                ? folder(cat) + 'evidence.json'
                : undefined
            }
          />
        )}
        {view === 'catalog' && cat && (
          <CatalogView
            cat={cat}
            table={table}
            filtered={filtered}
            go={go}
            params={params}
          />
        )}
        {view === 'quality' && cat && (
          <Quality
            cat={cat}
            runs={runs}
            go={go}
            params={params}
            intelligenceUrl={
              current || (local && !cat.release)
                ? folder(cat) + 'intelligence.json'
                : undefined
            }
          />
        )}
        {view === 'lineage' && cat && (
          <>
            <h1>{views.lineage}</h1>
            <Lineage cat={cat} params={params} go={go} filtered={filtered} />
          </>
        )}
        {view === 'occupations' && <OccupationalIntelligence />}
        {cat === undefined &&
          ['coverage', 'catalog', 'quality', 'lineage'].includes(view) && (
            <Missing loading />
          )}
        <footer>
          <small>
            {l('Catalog', 'Katalog')} · {date(cat?.generated_at)} ·{' '}
            {cat?.release?.slice(0, 12) ?? '—'}
          </small>
          <a href="#jobbricks">jobBricks ↗</a>
        </footer>
      </article>
    </div>
  )
}
