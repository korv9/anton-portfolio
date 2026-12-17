import { l } from '../i18n'
import { fmt, type Catalog, type Navigate } from './model'
import { Badge, Facts, Missing } from './parts'

export function CoverageView({
  cat,
  go,
}: {
  cat?: Catalog | null
  go: Navigate
}) {
  const c = cat?.coverage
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

  return (
    <>
      <h1>{l('Coverage', 'Täckning')}</h1>
      <p>
        {l(
          'Active open Data/IT canonical jobs in the current published warehouse, by contributing source and employer career-board health.',
          'Aktiva öppna kanoniska Data/IT-jobb i nuvarande publicerade datalager, uppdelat på bidragande källor och hälsa på arbetsgivares karriärsidor.',
        )}
      </p>

      <h2>{l('Market coverage summary', 'Sammanfattning av täckning')}</h2>
      <Facts
        items={{
          [l('Active canonical Data/IT jobs', 'Aktiva kanoniska Data/IT-jobb')]:
            c.open_jobs,
          [l('With Platsbanken reference', 'Med Platsbanken-referens')]: pbJobs,
          [l('Exclusive outside Platsbanken', 'Exklusivt utanför Platsbanken')]:
            `${fmt(externalOnly)} (${externalPct}%)`,
          [l('Identified employers', 'Identifierade arbetsgivare')]:
            c.employers,
          [l('Contributing sources', 'Bidragande källor')]: c.sources.length,
        }}
      />

      <h2>{l('Source contribution & overlap', 'Källbidrag och överlapp')}</h2>
      <div className="dp-scroll">
        <table>
          <thead>
            <tr>
              <th>{l('Source', 'Källa')}</th>
              <th>{l('Active jobs', 'Aktiva jobb')}</th>
              <th>{l('Exclusive', 'Exklusiva')}</th>
              <th>{l('Overlap', 'Överlapp')}</th>
              <th>{l('Exclusive share', 'Exklusiv andel')}</th>
              <th>{l('Employers', 'Arbetsgivare')}</th>
            </tr>
          </thead>
          <tbody>
            {c.sources.map((s) => {
              const share =
                s.jobs > 0 ? ((100 * s.exclusive) / s.jobs).toFixed(1) : '0.0'
              return (
                <tr key={s.name}>
                  <td>
                    <button
                      onClick={() =>
                        go({
                          view: 'sources',
                          source:
                            s.name === 'platsbanken'
                              ? 'job_assistant'
                              : s.name === 'ats'
                                ? 'job_ats'
                                : s.name === 'jsearch'
                                  ? 'job_jsearch'
                                  : s.name,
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

      <h2>{l('ATS career-board funnel', 'Karriärsidor (ATS-tratt)')}</h2>
      {ats.monitored > 0 ? (
        <>
          <Facts
            items={{
              [l('Monitored boards', 'Bevakade sidor')]: ats.monitored,
              [l('Verified OK', 'Verifierade OK')]: ats.verified,
              [l('Active with open jobs', 'Aktiva med öppna jobb')]: ats.active,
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
            <button onClick={() => go({ view: 'sources', source: 'job_ats' })}>
              {l('Inspect ATS source status', 'Granska ATS-källstatus')} →
            </button>
          </p>
        </>
      ) : (
        <Missing />
      )}
    </>
  )
}
