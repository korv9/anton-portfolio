import { useState } from 'react'
import { l } from '../../i18n'
import CodeBlock from './CodeBlock'
import type { HtrCell, HtrDemoData } from './types'

type Layer =
  'original' | 'table' | 'columns' | 'rows' | 'cells' | 'predictions' | 'flags'

const LAYERS: [Layer, [string, string]][] = [
  ['original', ['Original', 'Original']],
  ['table', ['Table', 'Tabell']],
  ['columns', ['Columns', 'Kolumner']],
  ['rows', ['Rows', 'Rader']],
  ['cells', ['Cells', 'Celler']],
  ['predictions', ['Predictions', 'Prediktioner']],
  ['flags', ['Flags', 'Flaggor']],
]

const DETECT_CODE = `import htr_tables as ht
from htr_tables import ledger

page = ledger.read_page(image, "07393-f007", "SE_SSA_0032-H07393")
# Generic CPU detector for any ruled scan:
# page = ht.detect_cells("register.png", document_id="07393", page_id="007")`

export default function DocumentViewer({ data }: { data: HtrDemoData }) {
  const [layer, setLayer] = useState<Layer>('cells')
  const defaultCell =
    data.cells.find((c) => c.row === 23 && c.col === 3) ?? data.cells[0]
  const [selected, setSelected] = useState<HtrCell>(defaultCell)

  const rowInfo = data.rows[selected.row]
  const activeCrop =
    selected.col === 0
      ? rowInfo?.name.crop
      : selected.col >= 3 && selected.col <= 5
        ? rowInfo?.birth.crop
        : null

  const { width, height, src } = data.image
  const [tx1, ty1, tx2, ty2] = data.geometry.table_box
  const vbX = Math.max(0, tx1 - 40)
  const vbY = Math.max(0, ty1 - 60)
  const vbW = Math.min(width - vbX, tx2 - tx1 + 140)
  const vbH = Math.min(height - vbY, ty2 - ty1 + 120)

  return (
    <section
      className="htr-section"
      id="htr-document"
      aria-labelledby="htr-doc-heading"
    >
      <div className="htr-step-head">
        <div>
          <h2 id="htr-doc-heading" className="htr-h2">
            {l('Detect the grid', 'Hitta cellerna')}
          </h2>
          <p className="htr-lead">
            {l(
              '189 cells detected on folio 7. Toggle layers or click any cell.',
              '189 celler hittade på folio 7. Växla lager eller klicka på en cell.',
            )}
          </p>
        </div>
        <CodeBlock code={DETECT_CODE} />
      </div>

      <div
        className="htr-tabs"
        role="group"
        aria-label={l('Document layers', 'Dokumentlager')}
      >
        {LAYERS.map(([key, label]) => (
          <button
            key={key}
            type="button"
            className="htr-tab"
            aria-pressed={layer === key}
            onClick={() => setLayer(key)}
          >
            {l(...label)}
          </button>
        ))}
      </div>

      <div className="htr-viewer-grid">
        <div className="htr-scan-stage">
          <svg
            className="htr-scan-svg"
            viewBox={`${vbX} ${vbY} ${vbW} ${vbH}`}
            role="img"
            aria-label={l(
              'Rotemansarkivet folio 7 with interactive cell overlay',
              'Rotemansarkivet folio 7 med interaktivt cellager',
            )}
          >
            <image href={src} x={0} y={0} width={width} height={height} />

            {layer === 'table' && (
              <rect
                x={tx1}
                y={ty1}
                width={tx2 - tx1}
                height={ty2 - ty1}
                fill="#1e6b52"
                fillOpacity={0.08}
                stroke="#1e6b52"
                strokeWidth={4}
              />
            )}

            {layer === 'columns' &&
              data.geometry.columns.map((col, idx) => {
                const [x1, y1, x2, y2] = col.box
                const stroke = idx % 2 === 0 ? '#1e6b52' : '#9a6320'
                return (
                  <rect
                    key={col.col}
                    x={x1}
                    y={y1}
                    width={x2 - x1}
                    height={y2 - y1}
                    fill={stroke}
                    fillOpacity={0.1}
                    stroke={stroke}
                    strokeWidth={3}
                  />
                )
              })}

            {layer === 'rows' &&
              data.geometry.rows.map((r, idx) => {
                const [x1, y1, x2, y2] = r.box
                return (
                  <rect
                    key={r.row}
                    x={x1}
                    y={y1}
                    width={x2 - x1}
                    height={y2 - y1}
                    fill={idx % 2 === 0 ? '#1e6b52' : '#9a6320'}
                    fillOpacity={0.09}
                    stroke="#1a1512"
                    strokeOpacity={0.45}
                    strokeWidth={1.5}
                  />
                )
              })}

            {(layer === 'cells' ||
              layer === 'predictions' ||
              layer === 'flags') &&
              data.cells.map((cell) => {
                const isSelected = cell.cell_id === selected.cell_id
                const hasReading = Boolean(cell.reading)
                const hasFlags = cell.flags.length > 0
                let stroke = '#1e6b52'
                let fill = '#1e6b52'
                let opacity = 0.06
                if (layer === 'predictions') {
                  stroke = hasReading ? '#1e6b52' : '#7a7169'
                  fill = hasReading ? '#1e6b52' : 'transparent'
                  opacity = hasReading ? 0.16 : 0
                } else if (layer === 'flags') {
                  stroke = hasFlags ? '#a83c38' : '#7a7169'
                  fill = hasFlags ? '#a83c38' : 'transparent'
                  opacity = hasFlags ? 0.22 : 0
                }
                if (isSelected) {
                  stroke = '#1a1512'
                  fill = '#9a6320'
                  opacity = 0.28
                }
                const pts = cell.polygon.map(([x, y]) => `${x},${y}`).join(' ')
                return (
                  <polygon
                    key={cell.cell_id}
                    className="htr-cell-hit"
                    points={pts}
                    fill={fill}
                    fillOpacity={opacity}
                    stroke={stroke}
                    strokeWidth={isSelected ? 4 : 1.8}
                    onClick={() => setSelected(cell)}
                  />
                )
              })}
          </svg>
        </div>

        <aside
          className="htr-inspector"
          aria-label={l('Selected cell', 'Vald cell')}
        >
          {activeCrop && (
            <div className="htr-inspector-crop">
              <img
                src={activeCrop}
                alt={l(
                  `Row ${selected.row + 1} crop`,
                  `Rad ${selected.row + 1} utklipp`,
                )}
              />
            </div>
          )}

          <dl className="htr-kv">
            <div>
              <dt>{l('Position', 'Position')}</dt>
              <dd className="htr-mono">
                {l('Row', 'Rad')} {selected.row + 1} · {l('Col', 'Kol')}{' '}
                {selected.col + 1}
              </dd>
            </div>
            <div>
              <dt>{l('Reading (unverified)', 'Läsning (overifierad)')}</dt>
              <dd>{selected.reading ?? l('Unread column', 'Oläst kolumn')}</dd>
            </div>
            {selected.normalized && (
              <div>
                <dt>{l('Normalized', 'Normaliserat')}</dt>
                <dd className="htr-mono">{selected.normalized}</dd>
              </div>
            )}
            {selected.confidence !== null && (
              <div>
                <dt>{l('Confidence', 'Säkerhet')}</dt>
                <dd className="htr-mono">{selected.confidence.toFixed(3)}</dd>
              </div>
            )}
            <div>
              <dt>{l('Box (px)', 'Box (px)')}</dt>
              <dd className="htr-mono">[{selected.box.join(', ')}]</dd>
            </div>
            {selected.flags.length > 0 && (
              <div>
                <dt>{l('Flags', 'Flaggor')}</dt>
                <dd>
                  {selected.flags.map((flag) => (
                    <span key={flag} className="htr-flag">
                      {flag}
                    </span>
                  ))}
                </dd>
              </div>
            )}
          </dl>
        </aside>
      </div>
    </section>
  )
}
