/**
 * Upcoming jobs in the role, place and period chosen, in two kinds kept apart:
 * - verified: Data/IT positions open on employers' own career boards (organisations.json positions),
 *   placed by the position's own location; one whose location names no municipality has no place
 *   and is shown only for the whole country;
 * - signals: the model's chance of a new Data/IT ad on Platsbanken within 60 days (signals.json),
 *   placed and given a role by the employer's own ads of the past year (employers.json: the
 *   municipalities they were for and the roles they were). A head office is never a place.
 */
import { l } from '../i18n'
import { https } from './data'
import type { Employers, Organisations, Signals } from './model'
import type { Query } from './query'
import { ALL_SWEDEN, inPlace, inProfile, placeOf } from './scope'

type Props = {
  query: Query
  orgs: Organisations
  signals: Signals | null
  employers: Employers | null
  counties: Map<string, string>
  since: string
  onEmployer: (number: string) => void
}

const SHOWN = 100

export default function WatchJobs({
  query,
  orgs,
  signals,
  employers,
  counties,
  since,
  onEmployer,
}: Props) {
  const whole = placeOf(query.place) === ALL_SWEDEN
  const positions = Object.entries(orgs.organisations)
    .flatMap(([id, o]) => (o.positions ?? []).map((p) => ({ id, o, p })))
    .filter(
      ({ p }) => inProfile(p.role, query.role) && (p.first_seen ?? '') >= since,
    )
    .filter(({ p }) =>
      p.municipality ? inPlace(p.municipality, p.county, query.place) : whole,
    )
    .sort((a, b) => (b.p.first_seen ?? '').localeCompare(a.p.first_seen ?? ''))
  const scored = signals?.gate.passed ? Object.entries(signals.employers) : []
  const leads = scored
    .map(([id, s]) => {
      const e = employers?.employers[id]
      const places = (e?.municipalities ?? []).filter(([m]) =>
        inPlace(m, counties.get(m) ?? null, query.place),
      )
      const roles = (e?.roles ?? []).filter(([r]) => inProfile(r, query.role))
      return { id, s, places, roles }
    })
    .filter((x) => x.places.length && x.roles.length)
    .sort(
      (a, b) =>
        b.s.percent - a.s.percent || a.s.name.localeCompare(b.s.name, 'sv'),
    )
  return (
    <>
      <h3>
        {l(
          'Open on career boards (verified)',
          'Öppna på karriärsidor (verifierade)',
        )}
      </h3>
      <p className="ja-muted">
        {l(
          `Positions first seen since ${since} on employers' own career boards (read ${orgs.sources.career_board ?? '–'}). The place is the position's own location; a position whose location names no municipality is shown only for all of Sweden.`,
          `Tjänster först sedda sedan ${since} på arbetsgivarnas egna karriärsidor (lästa ${orgs.sources.career_board ?? '–'}). Orten är tjänstens egen arbetsort; en tjänst vars ort inte anger någon kommun visas bara för Hela Sverige.`,
        )}
      </p>
      {positions.length === 0 ? (
        <p className="ja-empty" role="status">
          {l('No position matches.', 'Ingen tjänst matchar.')}
        </p>
      ) : (
        <ul className="ja-watch-list">
          {positions.slice(0, SHOWN).map(({ id, o, p }) => {
            const url = https(p.url)
            return (
              <li key={p.url}>
                {url ? (
                  <a href={url} rel="noreferrer" target="_blank">
                    {p.title}
                  </a>
                ) : (
                  <span>{p.title}</span>
                )}{' '}
                ·{' '}
                <button
                  type="button"
                  className="btn-quiet"
                  onClick={() => onEmployer(id)}
                >
                  {o.name}
                </button>
                <p className="ja-muted">
                  {p.municipality
                    ? `${p.municipality}, ${p.county}`
                    : l(
                        `Place not stated (${p.location ?? '–'})`,
                        `Ort ej angiven (${p.location ?? '–'})`,
                      )}{' '}
                  ·{' '}
                  {l(
                    `first seen ${p.first_seen}`,
                    `först sedd ${p.first_seen}`,
                  )}{' '}
                  · {l('source: its career board', 'källa: dess karriärsida')}
                </p>
              </li>
            )
          })}
        </ul>
      )}
      <h3>
        {l('Signs of hiring (model)', 'Signaler om rekrytering (modell)')}
      </h3>
      <p className="ja-muted">
        {signals?.gate.passed
          ? l(
              `A model result from ${signals.origin}: the chance of a new Data/IT ad on Platsbanken within 60 days. Role and place are those of the employer's own ads of the past year, not a stated vacancy.`,
              `Ett modellresultat från ${signals.origin}: chansen för en ny Data/IT-annons på Platsbanken inom 60 dagar. Roll och ort är de i arbetsgivarens egna annonser senaste året, inte en utlyst tjänst.`,
            )
          : l('No forecast today.', 'Ingen prognos i dag.')}
      </p>
      {leads.length > 0 && (
        <ul className="ja-watch-list">
          {leads.slice(0, SHOWN).map(({ id, s, places, roles }) => (
            <li key={id}>
              <button
                type="button"
                className="btn-quiet"
                onClick={() => onEmployer(id)}
              >
                {s.name}
              </button>{' '}
              · {l(`model: ${s.percent} %`, `modell: ${s.percent} %`)}
              {s.fresh_signal &&
                ` · ${l('Fresh external signal', 'Färsk extern signal')}`}
              {s.reasons && s.reasons.length > 0 && (
                <p className="ja-muted">
                  {l('Why now', 'Varför nu')}: {s.reasons.join(' · ')}
                </p>
              )}
              <p className="ja-muted">
                {l('Its ads were in', 'Dess annonser gällde')}{' '}
                {places
                  .slice(0, 3)
                  .map(([m, n]) => `${m} (${n})`)
                  .join(', ')}{' '}
                · {s.open} {l('open now', 'öppna nu')} · {l('roles', 'roller')}{' '}
                {roles.map(([r, n]) => `${r} (${n})`).join(', ')}
              </p>
            </li>
          ))}
        </ul>
      )}
    </>
  )
}
