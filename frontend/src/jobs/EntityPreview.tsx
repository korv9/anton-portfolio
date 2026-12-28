/**
 * Shared contextual preview shell for jobBricks entities (Ads, Employers, Contracts).
 * Uses native <dialog> showModal() for top-layer stacking, Escape dismissal, focus trapping,
 * focus restoration, and background scroll locking — styled as a Warm Espresso card on desktop
 * and a bottom sheet on mobile.
 */
import { type ReactNode, useEffect, useRef } from 'react'
import type { ExpTone } from './model'
import './entity-preview.css'

export type EntityPreviewProps = {
  open: boolean
  ariaLabel: string
  tone?: ExpTone
  closeLabel: string
  onClose: () => void
  /** Primary title, subtitle, and compact metadata */
  header: ReactNode
  /** Optional technology or skill strip */
  skills?: ReactNode
  /** Optional footer actions */
  actions?: ReactNode
  /** Scrollable body content */
  children: ReactNode
}

export default function EntityPreview({
  open,
  ariaLabel,
  tone = 'none',
  closeLabel,
  onClose,
  header,
  skills,
  actions,
  children,
}: EntityPreviewProps) {
  const dialogRef = useRef<HTMLDialogElement>(null)
  const triggerRef = useRef<HTMLElement | null>(null)

  useEffect(() => {
    const el = dialogRef.current
    if (!el || !open) return
    triggerRef.current =
      document.activeElement instanceof HTMLElement
        ? document.activeElement
        : null
    if (!el.open) {
      try {
        el.showModal()
      } catch {
        el.setAttribute('open', '')
      }
    }
    return () => {
      if (el.open) el.close()
      const prev = triggerRef.current
      triggerRef.current = null
      if (prev && prev.isConnected) {
        try {
          prev.focus({ preventScroll: true })
        } catch {
          // Ignore focus errors on detached/unfocusable nodes
        }
      }
    }
  }, [open])

  if (!open) return null

  return (
    <dialog
      ref={dialogRef}
      className="ep-dialog"
      aria-label={ariaLabel}
      data-exp={tone}
      onCancel={(e) => {
        e.preventDefault()
        onClose()
      }}
      onPointerDown={(e) => e.stopPropagation()}
      onClick={(e) => {
        if (e.target === e.currentTarget) onClose()
      }}
    >
      <article className="ep-card" data-exp={tone}>
        <header className="ep-head">
          <div className="ep-titles">{header}</div>
          <button
            type="button"
            className="ep-close"
            aria-label={closeLabel}
            onClick={onClose}
          >
            ×
          </button>
        </header>

        {skills && <div className="ep-skills">{skills}</div>}

        <div className="ep-body">{children}</div>

        {actions && <footer className="ep-actions">{actions}</footer>}
      </article>
    </dialog>
  )
}
