/**
 * One ad on the desk: title, employer and place, what the ad asks for (skills as tags, grouped
 * as the ad grades them), the ad itself, and an aside of quick facts with the reader's marks
 * (save, applied, close) and the way to apply, and below it the employer (Company). Every
 * technology is a button that filters the board on it.
 */
import { l } from '../i18n'
import { https, type Mine, type Row } from './data'
import AdText from './AdText'
import Company from './Company'
import { day, left } from './labels'
import { daysBetween } from './query'
import { stackFit } from './stack'

type Props = {
  row: Row
  opened: boolean
  /** Sets or clears a mark; a pressed button clears its own. */
  onMark: (id: string, mark: Mine | undefined) => void
  /** Where the marks are kept, said quietly under the buttons. */
  kept: string
  today: string
  /** The reader's stack (stack.ts); the fit and the tags follow it when it is not empty. */
  stack: string[]
  onBack: () => void
  /** Open ads with the most technologies in common (similar.ts), and their addresses. */
  similar: Row[]
  href: (id: string) => string
  /** Filters the board on a technology (features.json). */
  onSkill: (name: string) => void
  /** Searches the board for the employer's name. */
  /** Filters the board on the employer's organisation number. */
  onEmployer: (number: string) => void
}

const FIT_WORD: Record<string, [string, string]> = {
  strong: ['Strong', 'Stark'],
  possible: ['Possible', 'Möjlig'],
  stretch: ['Stretch', 'Utmaning'],
  outside: ['Outside', 'Utanför'],
}
const MARKS: [Mine, [string, string]][] = [
  ['saved', ['Save', 'Spara']],
  ['applied', ['Mark as applied', 'Markera som sökt']],
  ['closed', ['Close', 'Stäng']],
]

export default function AdDetail({
  row,
  opened,
  onMark,
  kept,
  today,
  stack,
  similar,
  href,
  onBack,
  onSkill,
  onEmployer,
}: Props) {
  const { ad, mine } = row
  const source = https(ad.source_url)
  const apply = https(ad.application_url) ?? source
  const place = [ad.municipality, ad.region].filter(Boolean).join(', ')
  const days = daysBetween(today, ad.application_deadline)
  const skills = row.features ?? []
  const own = stackFit(row, stack)
  const inStack = new Set(stack)

  return (
    <article className="ja-detail" aria-labelledby="ja-detail-title">
      <button type="button" className="btn-text ja-back" onClick={onBack}>
        <svg viewBox="0 0 12 12" width="12" height="12" aria-hidden="true">
          <path
            d="M8 2L4 6l4 4"
            fill="none"
            stroke="currentColor"
            strokeWidth="1.5"
          />
        </svg>
        {l('Back to the list', 'Tillbaka till listan')}
      </button>
      <div className="ja-detail-main">
        <h2 id="ja-detail-title">{ad.headline}</h2>
        <p className="ja-employer">
          {ad.employer}
          {place && ` · ${place}`}
        </p>

        {row.external ? (
          <section aria-labelledby="ja-external">
            {row.brief && <p className="ja-brief">{row.brief}</p>}
            <h3 id="ja-external">{l('The ad is on', 'Annonsen finns på')}</h3>
            <ul className="ja-similar">
              {row.external.map((x) => (
                <li key={x.url}>
                  <a href={x.url} target="_blank" rel="noreferrer">
                    {x.site} ↗
                  </a>
                </li>
              ))}
            </ul>
          </section>
        ) : (
          <AdText id={ad.id} opened={opened} source={source} />
        )}

        {skills.length > 0 && (
          <section aria-labelledby="ja-asks">
            <h3 id="ja-asks">
              {l('What the ad asks for', 'Vad annonsen efterfrågar')}
            </h3>
            <ul className="ja-tags" data-strength="ambiguous">
              {skills.map((skill) => (
                <li
                  key={skill}
                  data-have={(own && inStack.has(skill)) || undefined}
                >
                  <button type="button" onClick={() => onSkill(skill)}>
                    {skill}
                  </button>
                </li>
              ))}
            </ul>
            <p className="ja-label">
              {l(
                'The ad does not separate required from nice to have',
                'Annonsen skiljer inte på krav och meriterande',
              )}
            </p>
          </section>
        )}
        {similar.length > 0 && (
          <section aria-labelledby="ja-similar">
            <h3 id="ja-similar">{l('Similar ads', 'Liknande annonser')}</h3>
            <ul className="ja-similar">
              {similar.map((r) => (
                <li key={r.ad.id}>
                  <a href={href(r.ad.id)}>{r.ad.headline}</a>
                  <span className="ja-muted"> · {r.ad.employer}</span>
                </li>
              ))}
            </ul>
          </section>
        )}
        <Company
          number={ad.organisation_number}
          onSkill={onSkill}
          onEmployer={onEmployer}
        />
      </div>

      <aside className="ja-facts" aria-label={l('Quick facts', 'Snabbfakta')}>
        <dl>
          <div>
            <dt className="ja-label">{l('Apply by', 'Sök senast')}</dt>
            <dd>
              {day(ad.application_deadline)}
              {days != null && ` · ${left(days)}`}
            </dd>
          </div>
          {(ad.employment_type || ad.working_hours) && (
            <div>
              <dt className="ja-label">{l('Employment', 'Anställning')}</dt>
              <dd lang="sv">
                {[ad.employment_type, ad.working_hours]
                  .filter(Boolean)
                  .join(', ')}
              </dd>
            </div>
          )}
          <div>
            <dt className="ja-label">{l('Published', 'Publicerad')}</dt>
            <dd>{day(ad.published)}</dd>
          </div>
          {own && (
            <div>
              <dt className="ja-label">{l('Fit', 'Passform')}</dt>
              <dd>
                {l(
                  `${FIT_WORD[own.class][0]}: ${own.have.length} of ${own.have.length + own.missing.length} technologies in your stack`,
                  `${FIT_WORD[own.class][1]}: ${own.have.length} av ${own.have.length + own.missing.length} tekniker i din stack`,
                )}
              </dd>
            </div>
          )}
          {ad.removed_at && (
            <div>
              <dt className="ja-label">{l('Removed', 'Borttagen')}</dt>
              <dd>{day(ad.removed_at)}</dd>
            </div>
          )}
        </dl>
        <div className="ja-actions">
          {MARKS.map(([mark, name]) => (
            <button
              key={mark}
              type="button"
              className="btn-quiet"
              aria-pressed={mine === mark}
              onClick={() => onMark(ad.id, mine === mark ? undefined : mark)}
            >
              {l(...name)}
            </button>
          ))}
          <p className="ja-label ja-kept" key={mine ?? 'none'}>
            {kept}
          </p>
          {apply && (
            <a
              className="btn ja-apply"
              href={apply}
              target="_blank"
              rel="noreferrer"
            >
              {l('Apply at the employer', 'Sök hos arbetsgivaren')}
              <svg
                viewBox="0 0 24 24"
                width="14"
                height="14"
                aria-hidden="true"
              >
                <path
                  d="M7 17L17 7M9 7h8v8"
                  fill="none"
                  stroke="currentColor"
                  strokeWidth="2"
                />
              </svg>
            </a>
          )}
        </div>
      </aside>
    </article>
  )
}
