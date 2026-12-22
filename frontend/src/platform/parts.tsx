import { useEffect, useRef, type ReactNode } from 'react'
import { l } from '../i18n'
import { fmt, problem, type Navigate } from './model'
export function Badge({ value }: { value: string }) {
  const sv: Record<string, string> = {
    failed: 'Misslyckad',
    failure: 'Fel',
    fail: 'Fel',
    error: 'Fel',
    pass: 'Godkänd',
    ok: 'OK',
    success: 'Lyckad',
    cancelled: 'Avbruten',
    degraded: 'Nedsatt',
    critical: 'Kritisk',
    warning: 'Varning',
    warn: 'Varning',
    insufficient_history: 'Otillräcklig historik',
    skipped: 'Överhoppad',
    unknown: 'Okänt',
    delayed: 'Försenad',
    fresh: 'Aktuell',
    cached: 'Cachad',
    complete: 'Fullständig',
    partial: 'Delvis',
    likely_truncated: 'Troligen trunkerad',
    likely_truncated_100: 'Troligen trunkerad (100)',
    time_budget_exceeded: 'Tiden slut',
    skipped_budget: 'Överhoppad (tidsbudget)',
    skipped_disabled: 'Inaktiverad',
    clean: 'Ren',
    additive_drift: 'Additiv ändring',
    breaking_drift: 'Brytande ändring',
    baseline_initialized: 'Baslinje initierad',
    not_evaluated: 'Ej körd',
  }
  return (
    <span
      className={
        problem(value) ||
        [
          'delayed',
          'partial',
          'likely_truncated',
          'likely_truncated_100',
          'breaking_drift',
        ].includes(value)
          ? 'dp-bad'
          : ['pass', 'ok', 'success', 'fresh', 'complete', 'clean'].includes(
                value,
              )
            ? 'dp-good'
            : 'dp-muted'
      }
    >
      {l(value, sv[value] ?? value)}
    </span>
  )
}
export function Facts({ items }: { items: Record<string, unknown> }) {
  return (
    <dl>
      {Object.entries(items).map(([k, v]) => (
        <div key={k}>
          <dt>{k.replaceAll('_', ' ')}</dt>
          <dd>{fmt(v)}</dd>
        </div>
      ))}
    </dl>
  )
}
export function Inspect({
  title,
  close,
  children,
}: {
  title: string
  close: () => void
  children: ReactNode
}) {
  const ref = useRef<HTMLDialogElement>(null)
  useEffect(() => {
    const el = ref.current!
    el.showModal()
    return () => el.close()
  }, [])
  return (
    <dialog
      ref={ref}
      aria-label={title}
      className="dp-panel"
      onCancel={close}
      onClick={(e) => {
        if (
          e.target === ref.current &&
          e.clientX < ref.current.getBoundingClientRect().left
        )
          close()
      }}
    >
      <button className="dp-close" onClick={close}>
        {l('Close', 'Stäng')} ×
      </button>
      <h2>{title}</h2>
      {children}
    </dialog>
  )
}
export function Models({ names, go }: { names: string[]; go: Navigate }) {
  return (
    <div className="dp-tools">
      {names.length
        ? names.map((n) => (
            <button key={n} onClick={() => go({ view: 'catalog', table: n })}>
              <code>{n}</code>
            </button>
          ))
        : '—'}
    </div>
  )
}
export function Select({
  title,
  options,
  value,
  change,
}: {
  title: string
  options: string[]
  value: string
  change: (v: string) => void
}) {
  return (
    <select
      aria-label={title}
      value={value}
      onChange={(e) => change(e.target.value)}
    >
      <option value="">{title}</option>
      {[...new Set(options)].filter(Boolean).map((o) => (
        <option key={o}>{o}</option>
      ))}
    </select>
  )
}
export function Missing({ loading = false }: { loading?: boolean }) {
  return (
    <p role="status">
      {loading
        ? l('Loading…', 'Laddar…')
        : l(
            'No verified data available for this view.',
            'Verifierade data saknas för den här vyn.',
          )}
    </p>
  )
}
export function Copy({ value }: { value: string }) {
  const ref = useRef<HTMLButtonElement>(null)
  return (
    <button
      ref={ref}
      onClick={async () => {
        try {
          await navigator.clipboard.writeText(value)
          if (ref.current) ref.current.textContent = l('Copied', 'Kopierat')
        } catch {
          if (ref.current)
            ref.current.textContent = l('Copy failed', 'Kopiering misslyckades')
        }
      }}
    >
      {l('Copy', 'Kopiera')}
    </button>
  )
}
