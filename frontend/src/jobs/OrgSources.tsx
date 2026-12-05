/**
 * What is observed about one legal entity in each watched source (organisations.json): open ads on
 * Platsbanken, on other job boards and on its own career boards, each with the day the source was
 * last read, and its latest TED contract awards with every date named for what it is. A source that
 * does not cover the organisation says so; zero is only shown where the source was read.
 */
import { l } from '../i18n'
import { https } from './data'
import type { Award, Organisation, Organisations } from './model'

const money = (a: Award) =>
  a.value != null && a.currency
    ? `${Math.round(a.value).toLocaleString('sv-SE')} ${a.currency}`
    : null

/** True when every watched source covers the organisation and none shows an open ad. */
function noneObserved(o: Organisation) {
  return o.open.ads === 0 && o.open.elsewhere === 0 && o.open.career_board === 0
}

export function OpenBySource({
  org,
  sources,
}: {
  org: Organisation
  sources: Organisations['sources']
}) {
  const board =
    org.open.career_board == null
      ? org.career_boards > 0
        ? l(
            'its career board did not answer on the last day read',
            'karriärsidan svarade inte senaste läsdagen',
          )
        : l('no career board known', 'ingen känd karriärsida')
      : l(
          `${org.open.career_board} on its career board (${sources.career_board ?? '–'})`,
          `${org.open.career_board} på karriärsidan (${sources.career_board ?? '–'})`,
        )
  return (
    <div>
      <dt className="ja-label">
        {l('Open Data/IT ads', 'Öppna Data/IT-annonser')}
      </dt>
      <dd>
        {noneObserved(org)
          ? l(
              'No open Data/IT ad observed in the watched sources',
              'Ingen öppen Data/IT-annons observerad i bevakade källor',
            )
          : [
              l(
                `${org.open.ads} on Platsbanken (${sources.ads ?? '–'})`,
                `${org.open.ads} på Platsbanken (${sources.ads ?? '–'})`,
              ),
              l(
                `${org.open.elsewhere} only on other job boards (${sources.elsewhere ?? '–'})`,
                `${org.open.elsewhere} bara på andra jobbsajter (${sources.elsewhere ?? '–'})`,
              ),
              board,
            ].join(' · ')}
      </dd>
    </div>
  )
}

export function Awards({ awards }: { awards: Award[] }) {
  if (awards.length === 0) return null
  return (
    <div>
      <dt className="ja-label">
        {l(
          'Public IT contracts won (TED)',
          'Vunna offentliga IT-kontrakt (TED)',
        )}
      </dt>
      <dd>
        <ul className="ja-awards">
          {awards.map((a) => (
            <li key={a.publication_number}>
              <a
                href={https(
                  `https://ted.europa.eu/en/notice/-/detail/${encodeURIComponent(a.publication_number)}`,
                )}
                rel="noreferrer"
                target="_blank"
              >
                {a.buyer ?? a.publication_number}
              </a>
              {' · '}
              {[
                l(`published ${a.published}`, `publicerad ${a.published}`),
                a.decided &&
                  l(`decided ${a.decided}`, `tilldelad ${a.decided}`),
                a.signed && l(`signed ${a.signed}`, `undertecknad ${a.signed}`),
                a.framework && l('framework agreement', 'ramavtal'),
                a.winners != null &&
                  a.winners > 1 &&
                  l(
                    `one of ${a.winners} winners`,
                    `en av ${a.winners} vinnare`,
                  ),
                money(a),
              ]
                .filter(Boolean)
                .join(' · ')}
            </li>
          ))}
        </ul>
      </dd>
    </div>
  )
}
