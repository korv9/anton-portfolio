/**
 * The owner's page (?tab=about&owner): the scheduled runs of the last seven days and the owner's
 * tools.
 */
import { l } from '../i18n'
import Owner from './Owner'
import type { Delivered, Records } from './data'
import { clock } from './labels'

type Props = {
  data: Delivered
  available: boolean
  problem?: Records['problem']
  owner: boolean
  ownerTools: boolean
  onOwner: (owner: boolean) => void
}

export default function Sections({
  data,
  available,
  problem,
  owner,
  ownerTools,
  onOwner,
}: Props) {
  return (
    <div className="ja-sections">
      <section aria-labelledby="ja-ops">
        <h2 id="ja-ops">
          {l(
            'Scheduled runs, last seven days',
            'Schemalagda körningar, senaste sju dagarna',
          )}
        </h2>
        <Freshness ads={data.ads} status={data.status} />
        <div className="ja-table-wrap">
          <table className="ja-table">
            <thead>
              <tr>
                <th scope="col">{l('Day (UTC)', 'Dag (UTC)')}</th>
                <th scope="col" className="num">
                  {l('Runs', 'Körningar')}
                </th>
                <th scope="col" className="num">
                  {l('Failed', 'Misslyckade')}
                </th>
              </tr>
            </thead>
            <tbody>
              {data.status.runs.map((r) => (
                <tr key={r.day}>
                  <th scope="row">{r.day}</th>
                  <td className="num">{r.runs}</td>
                  <td className="num">{r.runs_failed}</td>
                </tr>
              ))}
            </tbody>
          </table>
        </div>
      </section>

      {ownerTools && (
        <Owner
          owner={owner}
          available={available}
          problem={problem}
          onOwner={onOwner}
        />
      )}
    </div>
  )
}

/** The last successful fetch and publication, and the measured delay from the source's change time. */
function Freshness({
  ads,
  status,
}: {
  ads: Delivered['ads']
  status: Delivered['status']
}) {
  const fetch = status.pipeline?.last_fetch
  const median = status.pipeline?.latency_minutes.median
  const runs = status.pipeline?.last_day
  const day = new Intl.DateTimeFormat('sv-SE', {
    timeZone: 'Europe/Stockholm',
  }).format(new Date())
  return (
    <p className="ja-freshness">
      {fetch && (
        <>
          {l('Last fetch', 'Senaste hämtning')}{' '}
          <time dateTime={fetch.at}>{clock(fetch.at, day)}</time>.{' '}
        </>
      )}
      {l('Last publication', 'Senaste publicering')}{' '}
      <time dateTime={ads.generated_at}>{clock(ads.generated_at, day)}</time>.
      {median != null &&
        ' ' +
          l(
            `Median delay from an ad's change at the source to publication, last day: ${Math.round(median)} min (near real time by polling every ten minutes).`,
            `Mediantid från att en annons ändras hos källan till publicering, senaste dygnet: ${Math.round(median)} min (nära realtid genom polling var tionde minut).`,
          )}
      {runs &&
        runs.runs + runs.failed > 0 &&
        ' ' +
          l(
            `Last day: ${runs.runs} runs, ${runs.failed} failed stages, ${runs.changes} changes${runs.run_seconds_median != null ? `, ${Math.round(runs.run_seconds_median)} s from fetch to publication of a change` : ''}, ${Math.round(runs.workers_ai_neurons)} Workers AI neurons.`,
            `Senaste dygnet: ${runs.runs} körningar, ${runs.failed} misslyckade steg, ${runs.changes} ändringar${runs.run_seconds_median != null ? `, ${Math.round(runs.run_seconds_median)} s från hämtning till publicering av en ändring` : ''}, ${Math.round(runs.workers_ai_neurons)} neurons i Workers AI.`,
          )}
    </p>
  )
}
