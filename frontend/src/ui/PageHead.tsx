/**
 * The head every project page shares, as "What does it even mean?" reads: the name, one
 * sentence, a short row of KPIs. Charts follow with a legend only; method folds away (Method).
 */
import type { ReactNode } from 'react'
import './page-head.css'

export type Kpi = { value: ReactNode; label: string }

export default function PageHead({
  title,
  sentence,
  lede = [],
  kpis = [],
}: {
  title: string
  /** Optional: a working tool such as #jobs goes straight from the name to its controls. */
  sentence?: string
  /** Paragraphs under the sentence, above the KPIs. */
  lede?: string[]
  kpis?: Kpi[]
}) {
  return (
    <header className="page-head">
      <h1 className="page-head-title">{title}</h1>
      {sentence && <p className="page-head-sentence">{sentence}</p>}
      {lede.map((p) => (
        <p key={p} className="page-head-lede">
          {p}
        </p>
      ))}
      {kpis.length > 0 && (
        <dl className="page-head-kpis">
          {kpis.map((k) => (
            <div key={k.label}>
              <dt>{k.label}</dt>
              <dd>{k.value}</dd>
            </div>
          ))}
        </dl>
      )}
    </header>
  )
}
