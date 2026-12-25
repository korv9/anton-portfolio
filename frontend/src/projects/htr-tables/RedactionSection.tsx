import { useState } from 'react'
import { l } from '../../i18n'
import CodeBlock from './CodeBlock'
import type { HtrDemoData } from './types'

const REDACT_CODE = `redacted = ht.redact_cells(page, columns=[0], replacement="[MASKERAD]")
masked = ht.mask_image(image, redacted, padding=4)`

export default function RedactionSection({ data }: { data: HtrDemoData }) {
  const [showMasked, setShowMasked] = useState(true)
  const red = data.pipeline_samples.redaction

  return (
    <section
      className="htr-section"
      id="htr-redaction"
      aria-labelledby="htr-redact-heading"
    >
      <div className="htr-step-head">
        <div>
          <h2 id="htr-redact-heading" className="htr-h2">
            {l('Redact PII', 'Maskera känslig data')}
          </h2>
          <p className="htr-lead">
            {l(
              'Mask chosen columns or Luhn-valid Swedish personnummer in both data and pixels.',
              'Dölj valda kolumner eller personnummer i både datan och själva skanningen.',
            )}
          </p>
        </div>
        <CodeBlock code={REDACT_CODE} />
      </div>

      <div className="htr-redact-grid">
        <div className="htr-redact-preview">
          <div
            className="htr-tabs"
            style={{ marginTop: 0 }}
            role="group"
            aria-label={l('Redaction preview', 'Förhandsvisning maskering')}
          >
            <button
              type="button"
              className="htr-tab"
              aria-pressed={showMasked}
              onClick={() => setShowMasked(true)}
            >
              {l('Masked (mask_image)', 'Maskerad (mask_image)')}
            </button>
            <button
              type="button"
              className="htr-tab"
              aria-pressed={!showMasked}
              onClick={() => setShowMasked(false)}
            >
              {l('Original', 'Original')}
            </button>
          </div>
          <div className="htr-inspector-crop">
            <img
              src={showMasked ? red.after_src : red.before_src}
              alt={
                showMasked
                  ? l(
                      'Folio 7 rows 21-26 with name column masked by mask_image',
                      'Folio 7 rad 21-26 med namnkolumn maskerad av mask_image',
                    )
                  : l(
                      'Unmasked folio 7 rows 21-26',
                      'Omaskerad folio 7 rad 21-26',
                    )
              }
            />
          </div>
        </div>

        <pre className="htr-output-pre">
          <code>{JSON.stringify(red.sample_cell, null, 2)}</code>
        </pre>
      </div>
    </section>
  )
}
