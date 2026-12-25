import { useState } from 'react'
import { l } from '../../i18n'
import type { HtrDemoData } from './types'

export default function HandwritingGallery({ data }: { data: HtrDemoData }) {
  const [guess, setGuess] = useState<string | null>(null)
  const { challenge } = data

  return (
    <section
      className="htr-section"
      id="htr-handwriting"
      aria-labelledby="htr-hw-heading"
    >
      <p className="htr-eyebrow">03</p>
      <h2 id="htr-hw-heading" className="htr-h2">
        {l('The handwriting', 'Handstilen')}
      </h2>
      <p className="htr-lead">
        {l(
          'Cell crops cut from folio 7. Hover any strip for the unverified prediction and score.',
          'Utklippta celler från folio 7. Hovra för overifierad prediktion och säkerhet.',
        )}
      </p>

      <div className="htr-gallery">
        {data.gallery.map((item) => (
          <figure key={item.id} className="htr-crop-item" tabIndex={0}>
            <img
              src={item.crop}
              alt={`${item.text} (${l('Row', 'Rad')} ${item.row_number})`}
              loading="lazy"
            />
            <figcaption className="htr-crop-meta">
              <span>{item.text}</span>
              {item.confidence !== null && (
                <span className="htr-crop-score">
                  {item.confidence.toFixed(3)}
                </span>
              )}
            </figcaption>
          </figure>
        ))}
      </div>

      <div className="htr-challenge" aria-labelledby="htr-challenge-heading">
        <h3 id="htr-challenge-heading" className="htr-h2">
          {l('29 or 27?', '29 eller 27?')}
        </h3>
        <p className="htr-lead">
          {l(
            'Row 24 birth date. Pick the day you read before revealing the two readers.',
            'Födelsedatum på rad 24. Välj dagen du läser innan de två läsarna visas.',
          )}
        </p>

        {challenge.crop && (
          <img
            className="htr-challenge-img"
            src={challenge.crop}
            alt={l(
              'Handwritten birth date from row 24 of ledger 07393 folio 7',
              'Handskrivet födelsedatum från rad 24 på folio 7',
            )}
          />
        )}

        <div className="htr-challenge-btns">
          {challenge.options.map((opt) => (
            <button
              key={opt}
              type="button"
              className="htr-guess-btn"
              aria-pressed={guess === opt}
              onClick={() => setGuess(opt)}
            >
              1850 Juni {opt}
            </button>
          ))}
        </div>

        {guess && (
          <div className="htr-challenge-reveal" role="status">
            <div className="htr-challenge-pair">
              <span>
                Swedish Lion: <strong>{challenge.swedish_lion.text}</strong> (
                {challenge.swedish_lion.confidence?.toFixed(3)})
              </span>
              <span>
                {l('AI assistant', 'AI-assistent')}:{' '}
                <strong>{challenge.assistant.text}</strong>
              </span>
            </div>
            <span>
              {l(
                'Neither reading is a human ground truth. Keeping the crop beside the value lets a reviewer decide.',
                'Ingen av läsningarna är mänskligt facit. Utklippet bredvid värdet gör att en granskare kan avgöra.',
              )}
            </span>
          </div>
        )}
      </div>
    </section>
  )
}
