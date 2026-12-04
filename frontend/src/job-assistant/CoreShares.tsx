/**
 * The core technologies of the role and place (shares.ts): each one's share of the current, unique
 * Platsbanken ads with whole text in the scope, with the count behind it and the size of the base.
 * A small base says so; an empty one says there is nothing to count. A technology adds to My stack,
 * which weighs the sort of the list and never changes a share.
 */
import { l } from '../i18n'
import { SMALL, type Share } from './shares'

type Props = {
  total: number
  shares: Share[]
  stack: string[]
  onStack: (stack: string[]) => void
}

const pct = (s: number) => `${Math.round(s * 100)} %`

export default function CoreShares({ total, shares, stack, onStack }: Props) {
  return (
    <section className="ja-core" aria-labelledby="ja-core-title">
      <h2 id="ja-core-title" className="ja-label">
        {l('Core technologies', 'Kärnteknik')}
      </h2>
      {total === 0 ? (
        <p className="ja-muted">
          {l(
            'No current Platsbanken ad with its whole text in this role and place.',
            'Ingen aktuell Platsbanken-annons med fulltext i den här rollen och orten.',
          )}
        </p>
      ) : (
        <>
          <p className="ja-muted">
            {l(
              `Share of the ${total} current Platsbanken ads with their whole text that name each.`,
              `Andel av de ${total} aktuella Platsbanken-annonserna med fulltext som nämner tekniken.`,
            )}
            {total < SMALL &&
              l(
                ` Few ads: the shares can move a lot.`,
                ` Litet underlag: andelarna kan ändras mycket.`,
              )}
          </p>
          <ul className="ja-core-list">
            {shares.map((s) => (
              <li key={s.name}>
                <button
                  type="button"
                  aria-pressed={stack.includes(s.name)}
                  title={l(
                    'Add to My stack (sort)',
                    'Lägg till i Min stack (sortering)',
                  )}
                  onClick={() =>
                    onStack(
                      stack.includes(s.name)
                        ? stack.filter((x) => x !== s.name)
                        : [...stack, s.name],
                    )
                  }
                >
                  <span>{s.name}</span>
                  <span className="ja-core-bar" aria-hidden="true">
                    <span style={{ inlineSize: pct(s.share) }} />
                  </span>
                  <span className="ja-count">
                    {pct(s.share)} · {s.ads}/{total}
                  </span>
                </button>
              </li>
            ))}
          </ul>
        </>
      )}
    </section>
  )
}
