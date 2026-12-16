/** Public contract awards for one legal entity. */
import { l } from '../i18n'
import { https } from './data'
import type { Award } from './model'

const money = (a: Award) =>
  a.value != null && a.currency
    ? `${Math.round(a.value).toLocaleString('sv-SE')} ${a.currency}`
    : null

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
