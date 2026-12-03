/**
 * Upcoming roles: the organisations with a verified event in the last 90 days (a Data/IT ad on
 * Platsbanken, open positions on its own career board, a TED contract award), from organisations.json, shown whether or not there is a
 * forecast; what is open now in each watched source; and, as a separate column, the model's chance
 * of a new Data/IT ad on Platsbanken within 60 days (signals.json, signals.py), only when the model
 * passed its test. A name filters the board on the organisation number.
 */
import { useState } from 'react'
import { l } from '../i18n'
import { loaded, useJson } from '../useJson'
import type { Organisation, Organisations, Signals } from './model'
import { noneObserved } from './OrgSources'

const SHOWN = 100
/** The day a source was last read, or that it was not read in this delivery. */
const read = (day: string | null) => day ?? l('not read', 'ej läst')
const RECENT_DAYS = 90

type Props = { onEmployer: (number: string) => void }
type Event = { day: string; what: [string, string] }

/** The organisation's latest verified event, if within RECENT_DAYS of `since`. */
function latest(
  o: Organisation,
  since: string,
  boardDay: string | null,
): Event | null {
  const found: Event[] = []
  // Open Data/IT positions on its own career board, read on boardDay: a verified event even
  // without an ad on Platsbanken (an employer found only through its board).
  if (boardDay && (o.open.career_board ?? 0) > 0)
    found.push({
      day: boardDay,
      what: [
        `${o.open.career_board} open on its career board`,
        `${o.open.career_board} öppna på karriärsidan`,
      ],
    })
  if (o.last_ad)
    found.push({ day: o.last_ad, what: ['Data/IT ad', 'Data/IT-annons'] })
  const a = o.awards[0]
  if (a)
    found.push({
      day: a.published,
      what: [
        `Contract award from ${a.buyer ?? 'a public buyer'}`,
        `Tilldelning från ${a.buyer ?? 'offentlig köpare'}`,
      ],
    })
  const best = found.sort((x, y) => y.day.localeCompare(x.day))[0]
  return best && best.day >= since ? best : null
}

function openText(o: Organisation) {
  if (noneObserved(o))
    return l(
      'None observed in the watched sources',
      'Ingen observerad i bevakade källor',
    )
  const board = o.open.career_board == null ? '–' : String(o.open.career_board)
  return `${o.open.ads} · ${o.open.elsewhere} · ${board}`
}

export default function Upcoming({ onEmployer }: Props) {
  const orgFile = useJson<Organisations>('job-assistant/organisations.json')
  const orgs = loaded(orgFile)
  const signals = loaded(useJson<Signals>('job-assistant/signals.json'))
  const [quiet, setQuiet] = useState(false)
  if (orgFile === null)
    return (
      <p className="ja-empty" role="status">
        {l('Loading…', 'Laddar…')}
      </p>
    )
  if (!orgs)
    return (
      <p className="ja-empty" role="status">
        {l(
          'The organisations could not be read.',
          'Organisationerna gick inte att läsa.',
        )}
      </p>
    )
  const forecast = signals?.gate.passed ? signals.employers : {}
  const since = new Date(
    Date.parse(orgs.generated_at) - RECENT_DAYS * 86_400_000,
  )
    .toISOString()
    .slice(0, 10)
  const rows = Object.entries(orgs.organisations)
    .map(([id, o]) => ({
      id,
      o,
      event: latest(o, since, orgs.sources.career_board),
      chance: forecast[id]?.percent,
    }))
    .filter((r) => r.event || r.chance != null)
    .filter((r) => !quiet || r.o.open.ads + r.o.open.elsewhere === 0)
    .sort(
      (a, b) =>
        (b.chance ?? -1) - (a.chance ?? -1) ||
        (b.event?.day ?? '').localeCompare(a.event?.day ?? '') ||
        a.o.name.localeCompare(b.o.name, 'sv'),
    )
  return (
    <section aria-labelledby="ja-upcoming-title">
      <h2 id="ja-upcoming-title">
        {l('Employers to watch', 'Arbetsgivare att bevaka')}
      </h2>
      <p className="ja-muted">
        {l(
          `Verified events in the last ${RECENT_DAYS} days. Open ads: Platsbanken (${read(orgs.sources.ads)}) · only other job boards (${read(orgs.sources.elsewhere)}) · own career board (${read(orgs.sources.career_board)}); – where the source does not cover it.`,
          `Belagda händelser senaste ${RECENT_DAYS} dagarna. Öppna annonser: Platsbanken (${read(orgs.sources.ads)}) · bara andra jobbsajter (${read(orgs.sources.elsewhere)}) · egen karriärsida (${read(orgs.sources.career_board)}); – där källan inte täcker.`,
        )}{' '}
        {signals?.gate.passed
          ? l(
              'Chance is a model result: a new Data/IT ad on Platsbanken within 60 days.',
              'Chans är ett modellresultat: ny Data/IT-annons på Platsbanken inom 60 dagar.',
            )
          : l(
              'No forecast today; the events stand on their own.',
              'Ingen prognos i dag; händelserna står för sig själva.',
            )}
      </p>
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
              <th scope="col">
                {l('Latest verified event', 'Senaste belagda händelse')}
              </th>
              <th scope="col">{l('Open ads', 'Öppna annonser')}</th>
              {signals?.gate.passed && (
                <th scope="col">{l('Model: chance', 'Modell: chans')}</th>
              )}
            </tr>
          </thead>
          <tbody>
            {rows.slice(0, SHOWN).map(({ id, o, event, chance }) => (
              <tr key={id}>
                <th scope="row">
                  <button
                    type="button"
                    className="btn-quiet"
                    onClick={() => onEmployer(id)}
                  >
                    {o.name}
                  </button>
                </th>
                <td>{event ? `${event.day} · ${l(...event.what)}` : '–'}</td>
                <td>{openText(o)}</td>
                {signals?.gate.passed && (
                  <td>{chance != null ? `${chance} %` : '–'}</td>
                )}
              </tr>
            ))}
          </tbody>
        </table>
      </div>
    </section>
  )
}
