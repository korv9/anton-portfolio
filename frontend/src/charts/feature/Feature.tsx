/**
 * The frame for the one chart each page opens with: a headline that says what the chart shows,
 * a line on how to read it, the chart (interactive, with a tooltip), a table of the same numbers
 * for anyone who would rather read than hover, and the source. Every feature chart on the site
 * uses it, so they read as one family.
 */
import { type ReactNode } from 'react'
import { l } from '../../i18n'
import './feature.css'

export function Feature({
  id,
  title,
  lead,
  controls,
  table,
  notes,
  source,
  children,
}: {
  id: string
  /** The finding, in a sentence. */
  title: ReactNode
  /** How to read the chart. */
  lead?: ReactNode
  controls?: ReactNode
  /** The same numbers as a table. */
  table?: ReactNode
  /** Method and caveats, folded away so the chart carries the page. */
  notes?: ReactNode
  source: ReactNode
  children: ReactNode
}) {
  return (
    <section className="feature" id={id} aria-labelledby={`${id}-title`}>
      <header className="feature-head">
        <div>
          <h2 id={`${id}-title`}>{title}</h2>
          {lead && <p className="feature-lead">{lead}</p>}
        </div>
        {controls && <div className="feature-controls">{controls}</div>}
      </header>
      <div className="feature-body">{children}</div>
      <footer className="feature-foot">
        {notes && (
          <details className="feature-table">
            <summary>{l('About the numbers', 'Om siffrorna')}</summary>
            <div className="feature-notes">{notes}</div>
          </details>
        )}
        {table && (
          <details className="feature-table">
            <summary>{l('Show as a table', 'Visa som tabell')}</summary>
            <div className="feature-table-wrap" tabIndex={0}>
              {table}
            </div>
          </details>
        )}
        <p className="feature-source">
          {l('Source', 'Källa')}: {source}
        </p>
      </footer>
    </section>
  )
}

/** Buttons that pick one of a few options, as the feature charts' controls. */
export function Pick<T extends string>({
  label,
  value,
  options,
  onChange,
}: {
  label: string
  value: T
  options: { value: T; label: string }[]
  onChange: (v: T) => void
}) {
  return (
    <div className="feature-pick" role="group" aria-label={label}>
      {options.map((o) => (
        <button
          key={o.value}
          type="button"
          aria-pressed={o.value === value}
          onClick={() => onChange(o.value)}
        >
          {o.label}
        </button>
      ))}
    </div>
  )
}
