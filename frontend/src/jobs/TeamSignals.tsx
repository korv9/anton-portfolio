/**
 * Team-building signals: open ads whose text explicitly states that the employer is building,
 * scaling, or hiring a team (features.json `facts[ad_id].team_signal`). A senior/lead ad may have
 * low direct fit for an IC search yet signal upcoming IC roles at that employer within 30–60 days.
 */
import { l } from '../i18n'
import { loaded, useJson } from '../useJson'
import { https } from './data'
import type { Delivered, Features } from './model'

type Props = {
  since: string
  onEmployer: (number: string) => void
}

export default function TeamSignals({ since, onEmployer }: Props) {
  const adsFile = loaded(useJson<Delivered['ads']>('job-assistant/ads.json'))
  const featuresFile = loaded(useJson<Features>('job-assistant/features.json'))
  if (!adsFile || !featuresFile)
    return (
      <p className="ja-empty" role="status">
        {l('Loading…', 'Laddar…')}
      </p>
    )
  const facts = featuresFile.facts ?? {}
  const rows = adsFile.ads
    .filter(
      (a) =>
        !a.removed_at &&
        !a.expired &&
        !a.duplicate_of &&
        Boolean(facts[a.id]?.team_signal) &&
        (a.published ?? a.first_seen).slice(0, 10) >= since,
    )
    .sort((a, b) =>
      (b.published ?? b.first_seen).localeCompare(a.published ?? a.first_seen),
    )

  if (rows.length === 0) {
    return (
      <p className="ja-empty" role="status">
        {l(
          'No team-building signals found in open ads for this period yet.',
          'Inga teambuilding-signaler hittades i öppna annonser under perioden ännu.',
        )}
      </p>
    )
  }

  return (
    <div className="ja-card">
      <ol className="ja-awards-feed">
        {rows.map((a) => {
          const quote = facts[a.id]?.team_signal ?? ''
          const url = https(a.source_url)
          return (
            <li key={a.id} className="ja-award-item">
              <div className="ja-watch-row-top">
                <strong>
                  {a.headline}
                  {a.municipality && ` · ${a.municipality}`}
                </strong>
                <span className="ja-muted">
                  {(a.published ?? a.first_seen).slice(0, 10)}
                </span>
              </div>
              <p className="ja-award-sub">
                {a.organisation_number ? (
                  <button
                    type="button"
                    className="ja-employer-link"
                    onClick={() => onEmployer(a.organisation_number!)}
                  >
                    {a.employer}
                  </button>
                ) : (
                  <span>{a.employer}</span>
                )}
                {url && (
                  <>
                    {' · '}
                    <a href={url} rel="noreferrer" target="_blank">
                      {l('Open ad ↗', 'Öppna annons ↗')}
                    </a>
                  </>
                )}
              </p>
              <p className="ja-muted">“{quote}”</p>
            </li>
          )
        })}
      </ol>
    </div>
  )
}
