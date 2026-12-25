import { useState } from 'react'
import { l } from '../../i18n'
import CodeBlock from './CodeBlock'
import type { HtrDemoData } from './types'

const CROP_CODE = `crop = ht.crop_cell(image, cell)
reading = ht.Reading("1850 Juni 29", "predicted", source="swedish-lion", confidence=0.993)
page = ht.with_readings(page, {page.cell_id(cell): reading}, date_layout="year month day")`

export default function HandwritingGallery({ data }: { data: HtrDemoData }) {
  const [guess, setGuess] = useState<string | null>(null)
  const { challenge } = data

  return (
    <section
      className="htr-section"
      id="htr-handwriting"
      aria-labelledby="htr-hw-heading"
    >
      <div className="htr-step-head">
        <div>
          <h2 id="htr-hw-heading" className="htr-h2">
            {l('Crop & read', 'Klipp och läs')}
          </h2>
          <p className="htr-lead">
            {l(
              'Each cell is cut with its ID intact, then paired with predictions from any reader.',
              'Varje cell klipps ut med sitt ID och kopplas till valfri läsmodell.',
            )}
          </p>
        </div>
        <CodeBlock code={CROP_CODE} />
      </div>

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
        <h3 id="htr-challenge-heading" className="htr-h3">
          {l('29 or 27?', '29 eller 27?')}
        </h3>
        <p className="htr-lead">
          {l(
            'Row 24 birth date. Pick what you read before revealing the two readers.',
            'Födelsedatum på rad 24. Välj vad du läser innan de två läsarna visas.',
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
                'Neither reading is human ground truth. Keeping the crop beside the value lets a reviewer decide.',
                'Ingen av läsningarna är mänskligt facit. Utklippet bredvid värdet gör att en granskare kan avgöra.',
              )}
            </span>
          </div>
        )}
      </div>
    </section>
  )
}
