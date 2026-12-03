/**
 * Upcoming roles: per employer the chance, in percent, that it posts a Data/IT ad within 60 days
 * (signals.json, platform/gold/job_assistant/signals.py), beside its open ads here and the
 * Data/IT positions open on its own career board. Published only when the model passed its
 * test; otherwise the tab says there is no forecast today. An employer's name filters the board.
 */
import { useState } from 'react'
import { l } from '../i18n'
import { loaded, useJson } from '../useJson'
import type { Signals } from './model'

const SHOWN = 100

type Props = { onEmployer: (name: string) => void }

export default function Upcoming({ onEmployer }: Props) {
  const file = useJson<Signals>('job-assistant/signals.json')
  const data = loaded(file)
  const [quiet, setQuiet] = useState(false)
  if (file === null)
    return (
      <p className="ja-empty" role="status">
        {l('Loading…', 'Laddar…')}
      </p>
    )
  const rows = Object.entries(data?.employers ?? {})
    .map(([id, e]) => ({ id, ...e }))
    .filter((e) => !quiet || e.open === 0)
    .sort((a, b) => b.percent - a.percent || a.name.localeCompare(b.name, 'sv'))
  if (!data || (rows.length === 0 && !quiet))
    return (
      <p className="ja-empty" role="status">
        {l('No forecast today.', 'Ingen prognos i dag.')}
      </p>
    )
  return (
    <section aria-labelledby="ja-upcoming-title">
      <h2 id="ja-upcoming-title">
        {l(
          'Employers likely to hire within 60 days',
          'Arbetsgivare som troligen rekryterar inom 60 dagar',
        )}
      </h2>
      <label className="ja-check">
        <input
          type="checkbox"
          checked={quiet}
          onChange={(e) => setQuiet(e.target.checked)}
        />{' '}
        {l('Only those with no open ad now', 'Bara de utan öppen annons nu')}
      </label>
      <div className="ja-table-wrap">
        <table className="ja-table">
          <thead>
            <tr>
              <th scope="col">{l('Employer', 'Arbetsgivare')}</th>
              <th scope="col">{l('Chance', 'Chans')}</th>
              <th scope="col">{l('Open ads here', 'Öppna annonser här')}</th>
              <th scope="col">{l('On its career page', 'På karriärsidan')}</th>
            </tr>
          </thead>
          <tbody>
            {rows.slice(0, SHOWN).map((e) => (
              <tr key={e.id}>
                <th scope="row">
                  <button
                    type="button"
                    className="btn-quiet"
                    onClick={() => onEmployer(e.name)}
                  >
                    {e.name}
                  </button>
                </th>
                <td>{e.percent} %</td>
                <td>{e.open}</td>
                <td>{e.ats_open ?? '–'}</td>
              </tr>
            ))}
          </tbody>
        </table>
      </div>
    </section>
  )
}
