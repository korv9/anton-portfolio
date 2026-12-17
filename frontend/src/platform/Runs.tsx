import { l } from '../i18n'
import { Badge, Facts, Inspect, Missing, Select } from './parts'
import { date, fmt, problem, repo, type Navigate, type Run } from './model'

function duration(n: number) {
  return n < 60
    ? fmt(n) + ' s'
    : Math.floor(n / 60) + ' min ' + fmt(Math.floor(n % 60)) + ' s'
}
function deltaDuration(diff: number) {
  const sign = diff > 0 ? '+' : diff < 0 ? '-' : ''
  return sign + duration(Math.abs(diff))
}
const ref = (r: Run) => r.id + '.' + r.attempt

export function Runs({
  runs,
  go,
  params,
}: {
  runs: Run[]
  go: Navigate
  params: URLSearchParams
}) {
  const status = params.get('result') || '',
    workflow = params.get('workflow') || ''
  const shown = runs.filter(
    (r) =>
      (!status || r.status === status) &&
      (!workflow || r.workflow === workflow),
  )
  const latest = runs.find(
    (r) => r.status === 'success' && (!workflow || r.workflow === workflow),
  )
  const open = (r: Run) =>
    go({
      run: r.id,
      attempt: String(r.attempt),
      stage: '',
      stageFilter: '',
      compare: '',
    })
  const back = () =>
    go({ run: '', attempt: '', compare: '', stage: '', stageFilter: '' })
  const id = params.get('run')
  if (!runs.length) return <Missing />
  if (!id)
    return (
      <>
        <div className="dp-tools">
          <Select
            title={l('All workflows', 'Alla flöden')}
            options={runs.map((r) => r.workflow)}
            value={workflow}
            change={(workflow) => go({ workflow })}
          />
          <Select
            title={l('All results', 'Alla resultat')}
            options={runs.map((r) => r.status)}
            value={status}
            change={(result) => go({ result })}
          />
          {latest && (
            <button onClick={() => open(latest)}>
              {l('Last successful run', 'Senaste lyckade körning')} →
            </button>
          )}
        </div>
        {shown.length ? (
          <div className="dp-scroll">
            <table>
              <thead>
                <tr>
                  <th>{l('Run', 'Körning')}</th>
                  <th>{l('Workflow', 'Flöde')}</th>
                  <th>{l('Outcome', 'Resultat')}</th>
                  <th>{l('Started', 'Start')}</th>
                  <th>{l('Duration', 'Tid')}</th>
                  <th>{l('Longest recorded step', 'Längsta uppmätta steg')}</th>
                </tr>
              </thead>
              <tbody>
                {shown.map((r) => {
                  const longest = r.stages.reduce<
                    (typeof r.stages)[number] | undefined
                  >(
                    (a, b) =>
                      a && a.duration_seconds > b.duration_seconds ? a : b,
                    undefined,
                  )
                  const issues = r.stages.filter((s) =>
                    problem(s.status),
                  ).length
                  return (
                    <tr key={ref(r)} onClick={() => open(r)}>
                      <td>
                        <button>
                          <code>{ref(r)}</code> →
                        </button>
                      </td>
                      <td>{r.workflow}</td>
                      <td>
                        <Badge value={r.status} />
                        {issues > 0 && (
                          <>
                            {' '}
                            <small>
                              ({issues}{' '}
                              {l(
                                issues === 1 ? 'stage issue' : 'stage issues',
                                issues === 1 ? 'stegvarning' : 'stegvarningar',
                              )}
                              )
                            </small>
                          </>
                        )}
                      </td>
                      <td>{date(r.started_at)}</td>
                      <td>{duration(r.duration_seconds)}</td>
                      <td>
                        {longest ? (
                          <>
                            {longest.step} ·{' '}
                            {duration(longest.duration_seconds)}
                          </>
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
        ) : (
          <Missing />
        )}
      </>
    )
  const run = runs.find(
    (r) =>
      r.id === id &&
      (!params.get('attempt') || String(r.attempt) === params.get('attempt')),
  )
  const history = (
    <button onClick={back}>← {l('All runs', 'Alla körningar')}</button>
  )
  if (!run)
    return (
      <>
        {history}
        <Missing />
      </>
    )
  const stage = run.stages.find((s) => s.step === params.get('stage'))
  const others = runs.filter((r) => r.workflow === run.workflow && r !== run)
  const compare = others.find((r) => ref(r) === params.get('compare'))
  const peak = Math.max(1, ...run.stages.map((s) => s.duration_seconds))
  const gh = repo + '/actions/runs/' + run.id + '/attempts/' + run.attempt
  return (
    <>
      <div className="dp-tools">
        {history}
        <a href={gh} target="_blank" rel="noreferrer">
          GitHub ↗
        </a>
        <a href={repo + '/commit/' + run.sha} target="_blank" rel="noreferrer">
          <code>{run.sha.slice(0, 8)}</code> ↗
        </a>
      </div>
      <h2>
        {run.workflow} · <code>{ref(run)}</code>
      </h2>
      <p>
        <Badge value={run.status} /> · {run.trigger} ·{' '}
        {duration(run.duration_seconds)} · {date(run.started_at)} →{' '}
        {date(run.completed_at)}
      </p>
      <div className="dp-tools">
        {others.length > 0 && (
          <select
            aria-label={l('Compare with', 'Jämför med')}
            value={compare ? ref(compare) : ''}
            onChange={(e) => go({ compare: e.target.value })}
          >
            <option value="">{l('Compare with…', 'Jämför med…')}</option>
            {others.map((r) => (
              <option key={ref(r)} value={ref(r)}>
                {date(r.started_at)} · {r.status} · {ref(r)}
              </option>
            ))}
          </select>
        )}
        {compare && (
          <span>
            {duration(compare.duration_seconds)} · Δ{' '}
            {deltaDuration(run.duration_seconds - compare.duration_seconds)}
          </span>
        )}
      </div>
      <h3>{l('Timeline', 'Tidslinje')}</h3>
      {(run.stages.some((s) => problem(s.status)) ||
        params.get('stageFilter') === 'issues') && (
        <div className="dp-bar">
          <button
            onClick={() =>
              go({
                stageFilter:
                  params.get('stageFilter') === 'issues' ? '' : 'issues',
              })
            }
          >
            {params.get('stageFilter') === 'issues'
              ? l('Show all stages', 'Visa alla steg')
              : l('Show problem stages only', 'Visa bara steg med problem')}
          </button>
        </div>
      )}
      {run.stages.length ? (
        run.stages
          .filter(
            (s) => params.get('stageFilter') !== 'issues' || problem(s.status),
          )
          .map((s, i) => {
            const previous = compare?.stages.find((p) => p.step === s.step)
            return (
              <button
                key={i}
                className="dp-bar"
                onClick={() => go({ stage: s.step })}
              >
                <span>
                  {s.step}
                  {problem(s.status) && (
                    <>
                      {' '}
                      · <Badge value={s.status} />
                    </>
                  )}
                </span>
                <meter
                  min={0}
                  max={peak}
                  value={s.duration_seconds}
                  aria-label={s.step + ' (s)'}
                />
                <span>
                  {duration(s.duration_seconds)}
                  {compare && (
                    <>
                      {' '}
                      · Δ{' '}
                      {previous
                        ? deltaDuration(
                            s.duration_seconds - previous.duration_seconds,
                          )
                        : '—'}
                    </>
                  )}
                </span>
              </button>
            )
          })
      ) : (
        <Missing />
      )}
      <h3>{l('Publication', 'Publicering')}</h3>
      <Facts
        items={{
          [l('Previous cursor', 'Föregående markör')]: date(
            run.previous_cursor,
          ),
          [l('Ingested through', 'Inläst till')]: date(run.cursor),
          [l('Published', 'Publicerad')]: date(run.published_at),
          Release: run.release,
          ...run.metrics,
        }}
      />
      {Object.keys(run.tests).length > 0 && (
        <>
          <h3>dbt</h3>
          <Facts items={run.tests} />
          <button onClick={() => go({ view: 'quality', run: ref(run) })}>
            {l('Test results', 'Testresultat')} →
          </button>
        </>
      )}
      {stage && (
        <Inspect title={stage.step} close={() => go({ stage: '' })}>
          <p>
            <Badge value={stage.status} /> · {duration(stage.duration_seconds)}
          </p>
          <Facts
            items={{
              [l('Started', 'Start')]: date(stage.started_at),
              [l('Completed', 'Slut')]: date(stage.completed_at),
              ...(stage.failure_reason
                ? { [l('Failure reason', 'Felorsak')]: stage.failure_reason }
                : {}),
              ...stage.metrics,
            }}
          />
          <div className="dp-tools">
            {stage.source && (
              <>
                <button
                  onClick={() => go({ view: 'sources', source: stage.source! })}
                >
                  {l('Source details', 'Källa')} →
                </button>
                <button
                  onClick={() =>
                    go({
                      view: 'catalog',
                      filterSource: stage.source!,
                      table: '',
                    })
                  }
                >
                  {l('Affected models', 'Berörda modeller')} →
                </button>
              </>
            )}
            {stage.step === 'dbt' && (
              <button onClick={() => go({ view: 'quality', run: ref(run) })}>
                {l('Test results', 'Testresultat')} →
              </button>
            )}
            <a href={gh} target="_blank" rel="noreferrer">
              GitHub ↗
            </a>
          </div>
        </Inspect>
      )}
    </>
  )
}
