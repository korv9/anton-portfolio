/**
 * The ad itself, the whole text as soon as it is there: the lead (first paragraph) and the rest.
 * The text is texts-remaining.json's, fetched only when the reader opens the ad, or asks for it
 * with "Read the whole ad" on the ad shown first (useAdText). Line breaks and bullets are kept
 * verbatim as written — no unnecessary "The ad" heading above the text.
 */
import { useState } from 'react'
import { l } from '../i18n'
import { https } from '../links'
import { splitLead } from './query'
import { useAdText } from './useJobData'

type Props = {
  id: string
  /** The ad was opened (not just shown first on a wide screen), so a missing text is fetched. */
  opened: boolean
  /** The original ad, an https link or none. */
  source?: string
}

export default function AdText({ id, opened, source }: Props) {
  const [asked, setAsked] = useState(false)
  const { text, loading, failed } = useAdText(id, opened || asked)
  const [lead, rest] = text ? splitLead(text) : ['', '']
  const fallback = source && (
    <a href={https(source)} target="_blank" rel="noreferrer">
      {l('Read original advertisement', 'Läs originalannonsen')}
    </a>
  )

  return (
    <section
      className="ja-ad-body"
      aria-label={l('Job advertisement', 'Jobbannons')}
    >
      {lead && <p className="ja-lead">{lead}</p>}
      {rest && <p className="ja-rest">{rest}</p>}
      {loading && (
        <p className="ja-muted" role="status">
          {l('Loading the ad…', 'Laddar annonsen…')}
        </p>
      )}
      {failed && (
        <p className="ja-muted">
          {l(
            'The text of this ad could not be loaded. ',
            'Texten i den här annonsen gick inte att läsa. ',
          )}
          {fallback}
        </p>
      )}
      {!text && !loading && !failed && (
        <button
          type="button"
          className="btn-quiet"
          onClick={() => setAsked(true)}
        >
          {l('Read the whole ad', 'Läs hela annonsen')}
        </button>
      )}
    </section>
  )
}
