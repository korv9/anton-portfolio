/** Quiet notices when delivered data is stale or an optional file failed to load. */
import { l } from '../i18n'
import type { Delivered } from './data'
import { day } from './labels'
import { parseTimestamp } from './query'

const STALE_MS = 2 * 864e5

/** Shown only when something is worth noting (stale feed or missing optional file). */
export function Notes({ data, now }: { data: Delivered; now: Date }) {
  const { ads, missing, status } = data
  const seen = status.fetched_until ?? ads.generated_at
  const stale =
    seen && now.getTime() - parseTimestamp(seen) > STALE_MS
      ? l(
          `The board was last updated on ${day(seen)}.`,
          `Tavlan uppdaterades senast ${day(seen)}.`,
        )
      : null
  const partial = missing.length
    ? l(
        'Some extra data did not load; the ads themselves are here.',
        'En del extradata lästes inte in; själva annonserna finns här.',
      )
    : null
  if (!stale && !partial) return null
  return (
    <div className="ja-notes" role="status">
      {stale && <p>{stale}</p>}
      {partial && <p>{partial}</p>}
    </div>
  )
}
