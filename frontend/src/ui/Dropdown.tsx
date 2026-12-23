/**
 * A button with a small panel anchored below it. The native popover closes it on Escape and on a
 * click outside, and keeps the page scrollable behind it.
 */
import { useEffect, useId, useRef, type ReactNode } from 'react'
import './dropdown.css'

type Props = {
  label: ReactNode
  /** The button's full accessible name, when the visible label is short or an icon. */
  name?: string
  className?: string
  panelClassName?: string
  /** Pin to the viewport, for a button inside a sticky header; otherwise it scrolls with the page. */
  fixed?: boolean
  align?: 'start' | 'end'
  /** Closes the panel when this value changes. */
  closeOn?: string
  children: ReactNode | ((close: () => void) => ReactNode)
}

export default function Dropdown({
  label,
  name,
  className = '',
  panelClassName = '',
  fixed = false,
  align = 'start',
  closeOn,
  children,
}: Props) {
  const id = useId()
  const button = useRef<HTMLButtonElement>(null)
  const panel = useRef<HTMLDivElement>(null)
  const close = () => {
    const inside = panel.current?.contains(document.activeElement)
    panel.current?.hidePopover?.()
    panel.current?.classList.remove('is-open')
    if (inside) button.current?.focus({ preventScroll: true })
  }
  useEffect(close, [closeOn])
  const place = () => {
    const at = button.current!.getBoundingClientRect()
    const style = panel.current!.style
    const page = document.documentElement
    style.position = fixed ? 'fixed' : 'absolute'
    style.top = `${at.bottom + 4 + (fixed ? 0 : scrollY)}px`
    if (align === 'end') {
      style.right = `${Math.max(8, page.clientWidth - at.right)}px`
      style.left = 'auto'
    } else {
      // The panel is not laid out yet; its width is capped by --dropdown-width.
      const width = Math.min(280, page.clientWidth - 16)
      style.left = `${Math.max(8, Math.min(at.left, page.clientWidth - width - 8))}px`
      style.right = 'auto'
    }
    style.maxHeight = `${Math.max(220, innerHeight - at.bottom - 16)}px`
  }
  return (
    <>
      <button
        ref={button}
        type="button"
        className={`dropdown-button ${className}`}
        popoverTarget={id}
        aria-label={name}
        onClick={(e) => {
          // Safari does not focus a tapped button, and closing returns focus to what had it.
          e.currentTarget.focus({ preventScroll: true })
          place()
          // Browsers from before the popover API: a plain toggle.
          if (!panel.current!.hidePopover)
            panel.current!.classList.toggle('is-open')
        }}
      >
        {label}
      </button>
      <div
        ref={panel}
        id={id}
        popover="auto"
        className={`dropdown-panel ${panelClassName}`}
      >
        {typeof children === 'function' ? children(close) : children}
      </div>
    </>
  )
}
