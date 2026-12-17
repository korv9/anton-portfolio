/**
 * Shared floating editorial left rail matching the Map view's GroupBar aesthetic:
 * borderless floating typography over a soft horizontal scrim fading bricks behind it,
 * with a clean HIDE/Filters toggle and reusable Section / Field / Option primitives
 * used across Ads, Employers, and Upcoming.
 */
import { useEffect, useState, type ReactNode } from 'react'
import { l } from '../i18n'

type RailProps = {
  openLabel?: string
  closeOnSelect?: boolean
  /** Large uppercase section heading at the top of the rail (e.g. "EMPLOYERS", "UPCOMING", "ADS"). */
  title: string
  /** Optional small counter / status line at the bottom of the rail. */
  footer?: ReactNode
  /** Optional reset action shown at the bottom when filters are active. */
  onReset?: () => void
  /** Accessible label for the aside region. */
  ariaLabel: string
  /** Content inside the rail (RailSection, RailField, RailOption, etc.). */
  children: ReactNode
}

export function EditorialRail({
  title,
  openLabel,
  closeOnSelect,
  footer,
  onReset,
  ariaLabel,
  children,
}: RailProps) {
  const [collapsed, setCollapsed] = useState(() =>
    typeof window !== 'undefined'
      ? window.matchMedia('(max-width: 959px)').matches
      : false,
  )

  useEffect(() => {
    if (!closeOnSelect) return
    const media = window.matchMedia('(max-width: 959px)')
    const update = () => setCollapsed(media.matches)
    media.addEventListener('change', update)
    return () => media.removeEventListener('change', update)
  }, [closeOnSelect])
  if (collapsed) {
    return (
      <div className="jm-editorial-collapsed">
        <button
          type="button"
          className="jm-ed-word jm-ed-word-strong"
          onClick={() => setCollapsed(false)}
          aria-expanded="false"
        >
          {openLabel ?? l('Filters', 'Filter')}
        </button>
      </div>
    )
  }

  return (
    <aside
      onClick={
        closeOnSelect
          ? (e) => {
              if (
                window.matchMedia('(max-width: 959px)').matches &&
                (e.target as Element).closest('a,button.jm-ed-item')
              )
                setCollapsed(true)
            }
          : undefined
      }
      onKeyDown={
        closeOnSelect
          ? (e) => {
              if (e.key === 'Escape') setCollapsed(true)
            }
          : undefined
      }
      className="jm-editorial-rail"
      aria-label={ariaLabel}
    >
      <div className="jm-ed-section">
        <div className="jm-ed-head-row">
          <h2 className="jm-ed-heading">{title}</h2>
          <button
            type="button"
            className="jm-ed-hide"
            onClick={() => setCollapsed(true)}
            aria-expanded="true"
            title={l('Hide controls', 'Dölj kontroller')}
          >
            {l('Hide', 'Dölj')}
          </button>
        </div>
      </div>

      {children}

      {(footer || onReset) && (
        <div className="jm-ed-foot">
          {footer && <span className="jm-ed-count">{footer}</span>}
          {onReset && (
            <button type="button" className="jm-ed-reset" onClick={onReset}>
              {l('Reset', 'Rensa')}
            </button>
          )}
        </div>
      )}
    </aside>
  )
}

export function RailSection({
  title,
  children,
}: {
  title: string
  children: ReactNode
}) {
  return (
    <div className="jm-ed-section">
      <h3 className="jm-ed-heading">{title}</h3>
      {children}
    </div>
  )
}

export function RailList({ children }: { children: ReactNode }) {
  return <div className="jm-ed-list">{children}</div>
}

export function RailInline({ children }: { children: ReactNode }) {
  return <div className="jm-ed-inline">{children}</div>
}

export function RailField({
  label,
  children,
}: {
  label: string
  children: ReactNode
}) {
  return (
    <div className="jm-ed-group">
      <span className="jm-ed-label">{label}</span>
      {children}
    </div>
  )
}

export type LegendItem = {
  tone: 'junior' | 'mid' | 'senior' | 'none'
  label: string
}

export function RailLegend({ items }: { items: LegendItem[] }) {
  return (
    <ul className="jm-ed-legend" aria-label={l('Color key', 'Färgförklaring')}>
      {items.map((item) => (
        <li key={item.label} className="jm-ed-legend-item">
          <span className={`jm-ed-swatch is-${item.tone}`} aria-hidden="true" />
          <span>{item.label}</span>
        </li>
      ))}
    </ul>
  )
}

export function RailOption({
  active,
  onClick,
  children,
  large,
}: {
  active?: boolean
  onClick: () => void
  children: ReactNode
  large?: boolean
}) {
  const base = large ? 'jm-ed-item' : 'jm-ed-word'
  return (
    <button
      type="button"
      aria-pressed={Boolean(active)}
      className={active ? `${base} is-active` : base}
      onClick={onClick}
    >
      {children}
    </button>
  )
}
