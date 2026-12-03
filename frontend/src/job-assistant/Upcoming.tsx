/**
 * Upcoming roles: the organisations with a verified event in the last 90 days (a Data/IT ad on
 * Platsbanken, open positions on its own career board, a TED contract award), from organisations.json, shown whether or not there is a
 * forecast; what is open now in each watched source; and, as a separate column, the model's chance
 * of a new Data/IT ad on Platsbanken within 60 days (signals.json, signals.py), only when the model
 * passed its test. A name filters the board on the organisation number. "New contract awards"
 * (AwardsFeed) lists the TED awards themselves. With a stack, "open" counts the ads naming it.
 */
import { useState } from 'react'
import { l } from '../i18n'
import { loaded, useJson } from '../useJson'
import type { Organisation, Organisations, Signals } from './model'
import AwardsFeed, { openForStack } from './AwardsFeed'

const SHOWN = 100
/** The day a source was last read, or that it was not read in this delivery. */
const read = (day: string | null) => day ?? l('not read', 'ej läst')
const RECENT_DAYS = 90

type Props = { onEmployer: (number: string) => void; stack: string[] }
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

/** Open ads per source (Platsbanken · other boards · career board): those naming the stack when
 * there is one, else every Data/IT ad; – where the source does not cover the organisation. */
function openCounts(o: Organisation, stack: string[]) {
  const m = stack.length ? openForStack(o, stack) : o.open
  return {
    m,
    none: m.ads === 0 && m.elsewhere === 0 && (m.career_board ?? 0) === 0,
    covered: m.career_board != null,
  }
}

function openText(o: Organisation, stack: string[]) {
  const { m, none, covered } = openCounts(o, stack)
  if (none && covered)
    return stack.length
      ? l(
          'No matching ad observed in the watched sources',
          'Ingen matchande annons observerad i bevakade källor',
        )
      : l(
          'No open Data/IT ad observed in the watched sources',
          'Ingen öppen Data/IT-annons observerad i bevakade källor',
        )
  return `${m.ads} · ${m.elsewhere} · ${m.career_board ?? '–'}`
}

export default function Upcoming({ onEmployer, stack }: Props) {
  const orgFile = useJson<Organisations>('job-assistant/organisations.json')
  const orgs = loaded(orgFile)
  const signals = loaded(useJson<Signals>('job-assistant/signals.json'))
  const [quiet, setQuiet] = useState(false)
  const [view, setView] = useState<'employers' | 'awards'>('employers')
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
    // No open ad observed now: none on Platsbanken, other boards or its career board (matching
    // the stack when there is one). A career board that is not covered stays in, shown as –.
    .filter((r) => !quiet || openCounts(r.o, stack).none)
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
      <nav className="ja-view" aria-label={l('View', 'Vy')}>
        {(
          [
            ['employers', ['Verified events', 'Belagda händelser']],
            ['awards', ['New contract awards', 'Nya tilldelningar']],
          ] as const
        ).map(([v, name]) => (
          <button
            key={v}
            type="button"
            className="ja-tab"
            aria-pressed={view === v}
            onClick={() => setView(v)}
          >
            {l(name[0], name[1])}
          </button>
        ))}
      </nav>
      {view === 'awards' ? (
        <AwardsFeed orgs={orgs} stack={stack} onEmployer={onEmployer} />
      ) : (
        <>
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
            {stack.length
              ? l(
                  'Only those with no open ad matching my stack',
                  'Bara de utan öppen annons som matchar min stack',
                )
              : l(
                  'Only those with no open ad now',
                  'Bara de utan öppen annons nu',
                )}
          </label>
          <div className="ja-table-wrap">
            <table className="ja-table">
              <thead>
                <tr>
                  <th scope="col">{l('Employer', 'Arbetsgivare')}</th>
                  <th scope="col">
                    {l('Latest verified event', 'Senaste belagda händelse')}
                  </th>
                  <th scope="col">
                    {stack.length
                      ? l(
                          'Open ads matching my stack',
                          'Öppna annonser som matchar min stack',
                        )
                      : l('Open Data/IT ads', 'Öppna Data/IT-annonser')}
                  </th>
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
                    <td>
                      {event ? `${event.day} · ${l(...event.what)}` : '–'}
                    </td>
                    <td>{openText(o, stack)}</td>
                    {signals?.gate.passed && (
                      <td>{chance != null ? `${chance} %` : '–'}</td>
                    )}
                  </tr>
                ))}
              </tbody>
            </table>
          </div>
        </>
      )}
    </section>
  )
}
