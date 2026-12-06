/**
 * Upcoming jobs in a clean 2-column white-card split:
 *   Left card: Verified Data/IT positions open on employers' own career boards.
 *   Right card: Model-scored employers likely to post a new Data/IT ad within 60 days.
 */
import { l } from '../i18n'
import { https } from './data'
import {
  ROLE_NAMES,
  type Employers,
  type Organisations,
  type Signals,
} from './model'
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
const prettyRole = (r: string) =>
  ROLE_NAMES[r]
    ? l(...ROLE_NAMES[r])
    : r.replace(/_/g, ' ').replace(/\b\w/g, (ch) => ch.toUpperCase())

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
    <div className="ja-ov-split">
      {/* Left white card: Verified career-board positions */}
      <section className="ja-card" aria-labelledby="ja-boards-head">
        <div className="ja-card-head">
          <h3 id="ja-boards-head">
            {l(
              'Open on career boards (verified)',
              'Öppna på karriärsidor (verifierade)',
            )}{' '}
            <span className="ja-count">{positions.length}</span>
          </h3>
        </div>
        {positions.length === 0 ? (
          <p className="ja-empty" role="status">
            {l('No position matches.', 'Ingen tjänst matchar.')}
          </p>
        ) : (
          <ul className="ja-watch-cards">
            {positions.slice(0, SHOWN).map(({ id, o, p }) => {
              const url = https(p.url)
              return (
                <li key={p.url} className="ja-watch-row">
                  <div className="ja-watch-row-top">
                    {url ? (
                      <a
                        className="ja-ov-link"
                        href={url}
                        rel="noreferrer"
                        target="_blank"
                      >
                        {p.title} ↗
                      </a>
                    ) : (
                      <strong>{p.title}</strong>
                    )}
                    <button
                      type="button"
                      className="ja-employer-link"
                      onClick={() => onEmployer(id)}
                    >
                      {o.name}
                    </button>
                  </div>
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
        <details className="ja-method-fold">
          <summary className="ja-label">
            {l('About career-board positions', 'Om karriärsidor')}
          </summary>
          <p className="ja-muted">
            {l(
              `Positions first seen since ${since} on employers' own career boards (read ${orgs.sources.career_board ?? '–'}).`,
              `Tjänster först sedda sedan ${since} på arbetsgivarnas egna karriärsidor (lästa ${orgs.sources.career_board ?? '–'}).`,
            )}
          </p>
        </details>
      </section>

      {/* Right white card: Model hiring signals */}
      <section className="ja-card" aria-labelledby="ja-signals-head">
        <div className="ja-card-head">
          <h3 id="ja-signals-head">
            {l('Signs of hiring (model)', 'Signaler om rekrytering (modell)')}{' '}
            <span className="ja-count">{leads.length}</span>
          </h3>
        </div>
        {!signals?.gate.passed ? (
          <p className="ja-empty" role="status">
            {l('No forecast today.', 'Ingen prognos i dag.')}
          </p>
        ) : leads.length === 0 ? (
          <p className="ja-empty" role="status">
            {l('No signal matches.', 'Ingen signal matchar.')}
          </p>
        ) : (
          <ul className="ja-watch-cards">
            {leads.slice(0, SHOWN).map(({ id, s, places, roles }) => (
              <li key={id} className="ja-watch-row">
                <div className="ja-watch-row-top">
                  <button
                    type="button"
                    className="ja-ov-link"
                    onClick={() => onEmployer(id)}
                  >
                    {s.name}
                  </button>
                  <span className="ja-accent-num">
                    {l(`model: ${s.percent} %`, `modell: ${s.percent} %`)}
                  </span>
                </div>
                {s.reasons && s.reasons.length > 0 && (
                  <p className="ja-muted">
                    {l('Why now', 'Varför nu')}: {s.reasons.join(' · ')}
                  </p>
                )}
                <p className="ja-muted">
                  {places
                    .slice(0, 3)
                    .map(([m, n]) => `${m} (${n})`)
                    .join(', ')}{' '}
                  · {s.open} {l('open now', 'öppna nu')} ·{' '}
                  {roles
                    .slice(0, 3)
                    .map(([r, n]) => `${prettyRole(r)} (${n})`)
                    .join(', ')}
                </p>
              </li>
            ))}
          </ul>
        )}
        {signals?.gate.passed && (
          <details className="ja-method-fold">
            <summary className="ja-label">
              {l('About the model', 'Om modellen')}
            </summary>
            <p className="ja-muted">
              {l(
                `Model from ${signals.origin}: chance of a new Data/IT ad on Platsbanken within 60 days based on the employer's recent ads.`,
                `Modell från ${signals.origin}: chans för en ny Data/IT-annons på Platsbanken inom 60 dagar baserat på arbetsgivarens senaste annonser.`,
              )}
            </p>
          </details>
        )}
      </section>
    </div>
  )
}
