/**
 * Sharp, borderless Warm Espresso detail lightbox for clicking any <Brick />.
 * Used across About me, Architecture/ER diagrams, and brick detail previews.
 */
import { useEffect, type ReactNode } from 'react'
import { l } from '../../i18n'
import type { BrickTone } from './Brick'

export type BrickModalData = {
  tone: BrickTone
  title: string
  subtitle?: string
  period?: string
  summary?: string
  parts?: { heading: string; text: string }[]
  tech?: string[]
  footer?: ReactNode
}

export default function BrickModal({
  data,
  onClose,
}: {
  data: BrickModalData | null
  onClose: () => void
}) {
  useEffect(() => {
    if (!data) return
    const onKey = (e: KeyboardEvent) => {
      if (e.key === 'Escape') onClose()
    }
    window.addEventListener('keydown', onKey)
    return () => window.removeEventListener('keydown', onKey)
  }, [data, onClose])

  if (!data) return null

  return (
    <div
      className="jb-modal-backdrop"
      role="dialog"
      aria-modal="true"
      aria-label={data.title}
      onClick={onClose}
    >
      <div
        className="jb-modal"
        data-brick={data.tone}
        onClick={(e) => e.stopPropagation()}
      >
        <div className="jb-modal-head">
          <div>
            <h3 className="jb-modal-title">{data.title}</h3>
            {(data.subtitle || data.period) && (
              <p className="jb-modal-sub">
                {data.subtitle}
                {data.subtitle && data.period && ' · '}
                {data.period && (
                  <span className="jb-modal-period">{data.period}</span>
                )}
              </p>
            )}
          </div>
          <button
            type="button"
            className="jb-modal-close"
            aria-label={l('Close', 'Stäng')}
            onClick={onClose}
          >
            ×
          </button>
        </div>

        {data.summary && <p className="jb-modal-summary">{data.summary}</p>}

        {data.parts && data.parts.length > 0 && (
          <div className="jb-modal-parts">
            {data.parts.map((p) => (
              <div key={p.heading}>
                <h4 className="jb-modal-part-title">{p.heading}</h4>
                <p className="jb-modal-part-text">{p.text}</p>
              </div>
            ))}
          </div>
        )}

        {data.tech && data.tech.length > 0 && (
          <p className="jb-modal-tech">
            {data.tech.map((tech, i) => (
              <span key={tech} className={i < 3 ? 'jb-tag-hi' : 'jb-tag-lo'}>
                {tech}
              </span>
            ))}
          </p>
        )}

        {data.footer}
      </div>
    </div>
  )
}
