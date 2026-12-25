import { useState } from 'react'
import { l } from '../../i18n'
import CodeBlock from './CodeBlock'
import type { HtrDemoData } from './types'

const EXPORT_CODE = `rows = list(ht.row_records(page, {0: "name_and_occupation"}))
page.write.parquet(path="output/register", level="cell", mode="append")
page.write.page_xml(path="output/page.xml")`

export default function TraceabilityViewer({ data }: { data: HtrDemoData }) {
  const [activeIdx, setActiveIdx] = useState(23)
  const row = data.rows[activeIdx] ?? data.rows[0]
  const { width, height, src } = data.image

  const [nx1, ny1, nx2, ny2] = row.name.box
  const [bx1, by1, bx2, by2] = row.birth.box
  const padX = 90
  const padY = 95
  const minX = Math.max(0, Math.min(nx1, bx1) - padX)
  const minY = Math.max(0, Math.min(ny1, by1) - padY)
  const maxX = Math.min(width, Math.max(nx2, bx2) + padX)
  const maxY = Math.min(height, Math.max(ny2, by2) + padY)

  return (
    <section
      className="htr-section"
      id="htr-traceability"
      aria-labelledby="htr-trace-heading"
    >
      <div className="htr-step-head">
        <div>
          <h2 id="htr-trace-heading" className="htr-h2">
            {l('Structured columns & rows', 'Strukturerad tabell')}
          </h2>
          <p className="htr-lead">
            {l(
              'Click any row to jump directly to its handwritten source on folio 7.',
              'Klicka på en rad för att hoppa direkt till handskriften på folio 7.',
            )}
          </p>
        </div>
        <CodeBlock code={EXPORT_CODE} />
      </div>

      <div className="htr-trace-grid">
        <div className="htr-table-scroll">
          <table className="htr-table">
            <thead>
              <tr>
                <th>{l('Row', 'Rad')}</th>
                <th>{l('Name', 'Namn')}</th>
                <th>{l('Occupation', 'Yrke')}</th>
                <th>{l('Birth date', 'Födelsedatum')}</th>
                <th>{l('Score', 'Säkerhet')}</th>
              </tr>
            </thead>
            <tbody>
              {data.rows.map((r, idx) => {
                const fullName =
                  [r.name.given_names, r.name.surname]
                    .filter(Boolean)
                    .join(' ') || r.name.raw
                return (
                  <tr
                    key={r.record_id}
                    aria-selected={idx === activeIdx}
                    onClick={() => setActiveIdx(idx)}
                  >
                    <td className="htr-mono">{r.row_number}</td>
                    <td>{fullName || '—'}</td>
                    <td>{r.name.occupation || '—'}</td>
                    <td className="htr-mono">
                      {r.birth.normalized ?? (r.birth.raw || '—')}
                    </td>
                    <td className="htr-mono">
                      {r.birth.confidence !== null
                        ? r.birth.confidence.toFixed(3)
                        : '—'}
                    </td>
                  </tr>
                )
              })}
            </tbody>
          </table>
        </div>

        <div className="htr-trace-sticky">
          <div className="htr-zoom-box">
            <svg
              viewBox={`${minX} ${minY} ${maxX - minX} ${maxY - minY}`}
              role="img"
              aria-label={l(
                `Zoomed folio view for row ${row.row_number}`,
                `Inzoomad vy av rad ${row.row_number}`,
              )}
            >
              <image href={src} x={0} y={0} width={width} height={height} />
              <rect
                x={nx1}
                y={ny1}
                width={nx2 - nx1}
                height={ny2 - ny1}
                fill="#1e6b52"
                fillOpacity={0.14}
                stroke="#1e6b52"
                strokeWidth={3}
              />
              <rect
                x={bx1}
                y={by1}
                width={bx2 - bx1}
                height={by2 - by1}
                fill="#9a6320"
                fillOpacity={0.16}
                stroke="#9a6320"
                strokeWidth={3}
              />
            </svg>
          </div>

          <div className="htr-trace-crops">
            <div className="htr-trace-crop-card">
              <span className="htr-crop-label">
                {l('Name cell', 'Namncell')}
              </span>
              {row.name.crop && (
                <img
                  src={row.name.crop}
                  alt={row.name.raw || l('Empty cell', 'Tom cell')}
                />
              )}
              <span className="htr-mono" style={{ fontSize: '0.84rem' }}>
                {row.name.raw || '—'}
              </span>
            </div>

            <div className="htr-trace-crop-card">
              <span className="htr-crop-label">
                {l('Birth strip', 'Födelseremsa')}
              </span>
              {row.birth.crop && (
                <img
                  src={row.birth.crop}
                  alt={row.birth.raw || l('Empty strip', 'Tom remsa')}
                />
              )}
              <span className="htr-mono" style={{ fontSize: '0.84rem' }}>
                {row.birth.raw || '—'}
                {row.birth.normalized ? ` → ${row.birth.normalized}` : ''}
              </span>
            </div>
          </div>
        </div>
      </div>
    </section>
  )
}
