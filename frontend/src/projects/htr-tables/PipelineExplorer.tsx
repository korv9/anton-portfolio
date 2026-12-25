import { useState } from 'react'
import { l } from '../../i18n'
import type { HtrDemoData } from './types'

type StepId = 'detect' | 'cut' | 'read' | 'normalize' | 'export'

type StepSpec = {
  id: StepId
  label: [string, string]
  note: [string, string]
  code: string
}

const STEPS: StepSpec[] = [
  {
    id: 'detect',
    label: ['Detect', 'Detektera'],
    note: [
      'Form-specific ledger-v3 finds 189 cells (27×7) on folio 7. Generic ht.detect_cells() runs on any ruled page.',
      'Formspecifika ledger-v3 hittar 189 celler (27×7) på folio 7. Generella ht.detect_cells() fungerar på godtyckliga rutnät.',
    ],
    code: `import htr_tables as ht
from htr_tables import ledger

image = ledger.decode(source.read_bytes())
page = ledger.read_page(image, "07393-f007", "SE_SSA_0032-H07393")
# Generic CPU detector for any ruled scan:
# page = ht.detect_cells(source="register.png", document_id="07393", page_id="007")`,
  },
  {
    id: 'cut',
    label: ['Cut', 'Klipp'],
    note: [
      'Each cell keeps its polygon and cell_id when cut into an image crop for external recognition.',
      'Varje cell behåller sin polygon och sitt cell_id när den klipps ut för extern textigenkänning.',
    ],
    code: `cell = page.cells[0]
crop = ht.cut(image, cell)
print(page.cell_id(cell), cell.box, crop.image.shape)`,
  },
  {
    id: 'read',
    label: ['Read', 'Läs'],
    note: [
      'Attach predictions from Swedish Lion, HTRflow, or your own model. Competing readings stay ordered.',
      'Koppla prediktioner från Swedish Lion, HTRflow eller egen modell. Alternativa läsningar bevaras i ordning.',
    ],
    code: `reading = ht.Reading(
    "1850 Juni 29",
    "predicted",
    source="swedish-lion",
    confidence=0.993,
)
page = ht.with_readings(page, {cell_id: reading}, date_layout="year month day")`,
  },
  {
    id: 'normalize',
    label: ['Normalize', 'Normalisera'],
    note: [
      'Calendar normalization validates historical dates and keeps raw text untouched.',
      'Kalendernormalisering validerar historiska datum och lämnar råtexten oförändrad.',
    ],
    code: `date = ht.normalize_date("1850 Juni 29", "year month day")
print(date.raw_text, "->", date.normalized_date, date.status)
# 1850 Juni 29 -> 1850-06-29 valid`,
  },
  {
    id: 'export',
    label: ['Export', 'Exportera'],
    note: [
      'Write typed Arrow/Parquet datasets, JSONL, CSV, or PAGE XML 2019 with atomic writes.',
      'Skriv typade Arrow/Parquet-dataset, JSONL, CSV eller PAGE XML 2019 atomiskt.',
    ],
    code: `page.write.parquet(path="output/register", level="cell", mode="append")
page.write.jsonl(path="output/cells.jsonl", level="cell")
page.write.page_xml(path="output/page.xml")`,
  },
]

export default function PipelineExplorer({ data }: { data: HtrDemoData }) {
  const [stepId, setStepId] = useState<StepId>('detect')
  const [copied, setCopied] = useState(false)
  const step = STEPS.find((s) => s.id === stepId) ?? STEPS[0]
  const row24 = data.rows[23]

  const copyCode = async () => {
    try {
      await navigator.clipboard.writeText(step.code)
      setCopied(true)
      setTimeout(() => setCopied(false), 1500)
    } catch {
      setCopied(false)
    }
  }

  const outputPreview = () => {
    if (stepId === 'detect') {
      return `document_id: "${data.document_id}"\npage_id:     "${data.page_id}"\ngrids:       1 (27 rows × 7 cols)\ncells:       ${data.pipeline_samples.cell_count}\nrefused:     0`
    }
    if (stepId === 'cut') {
      return `cell_id: "${row24.name.cell_id}"\nbox_px:  [${row24.name.box.join(', ')}]\ncrop:    "${row24.name.crop}"`
    }
    if (stepId === 'read') {
      return JSON.stringify(
        {
          record_id: row24.record_id,
          birth_raw: row24.birth.raw,
          confidence: row24.birth.confidence,
          assistant: row24.birth.assistant_comparison,
          status: 'unverified',
        },
        null,
        2,
      )
    }
    if (stepId === 'normalize') {
      const ex = data.pipeline_samples.date_norm_example
      return `raw_text:        "${ex.input}"\nnormalized_date: "${ex.normalized}"\nstatus:          "${ex.status}"`
    }
    return data.pipeline_samples.page_xml_preview
  }

  return (
    <section
      className="htr-section"
      id="htr-pipeline"
      aria-labelledby="htr-pipe-heading"
    >
      <p className="htr-eyebrow">04</p>
      <h2 id="htr-pipe-heading" className="htr-h2">
        {l('Library pipeline', 'Bibliotekets pipeline')}
      </h2>
      <p className="htr-lead">
        {l(
          'Five steps from raw scan to typed records, generated directly by htr-tables.',
          'Fem steg från rå skanning till typad data, körda direkt med htr-tables.',
        )}
      </p>

      <div
        className="htr-tabs"
        role="group"
        aria-label={l('Pipeline steps', 'Pipeline-steg')}
      >
        {STEPS.map((s, idx) => (
          <button
            key={s.id}
            type="button"
            className="htr-tab"
            aria-pressed={stepId === s.id}
            onClick={() => {
              setStepId(s.id)
              setCopied(false)
            }}
          >
            {idx + 1}. {l(...s.label)}
          </button>
        ))}
      </div>

      <div className="htr-pipeline-grid">
        <div className="htr-code-wrap">
          <button type="button" className="htr-copy-btn" onClick={copyCode}>
            {copied ? l('Copied', 'Kopierad') : l('Copy', 'Kopiera')}
          </button>
          <pre>
            <code>{step.code}</code>
          </pre>
        </div>

        <div className="htr-output-pane">
          <p className="htr-lead" style={{ marginTop: 0 }}>
            {l(...step.note)}
          </p>
          {stepId === 'cut' && row24.name.crop && (
            <div className="htr-inspector-crop">
              <img
                src={row24.name.crop}
                alt={l('Cut cell crop example', 'Exempel på utklippt cell')}
              />
            </div>
          )}
          <pre className="htr-output-pre">
            <code>{outputPreview()}</code>
          </pre>
        </div>
      </div>
    </section>
  )
}
