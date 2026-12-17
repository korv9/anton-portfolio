/** Display names for the job assistant's marks, numbers and dates. */
import { currentLocale, l } from '../i18n'
import { type Facts, type Mine } from './data'
import { ROLE_NAMES } from './model'
import { parseTimestamp } from './query'

const MARK: Record<Mine, [string, string]> = {
  saved: ['Saved', 'Sparad'],
  applied: ['Applied', 'Sökt'],
  closed: ['Closed', 'Stängd'],
}

export const markLabel = (m: Mine) => l(...MARK[m])
const locale = () => (currentLocale() === 'sv' ? 'sv-SE' : 'en-GB')
/** A count or measure in the reader's language: 1 234 or 1,234. */
export const num = (v: number, digits = 0) =>
  v.toLocaleString(locale(), { maximumFractionDigits: digits })
/** A share as "27%" in English and "27 %" in Swedish. */
export const pct = (v: number, digits = 0) =>
  l(`${num(v, digits)}%`, `${num(v, digits)} %`)
/** A source time (Stockholm local already) as "12 Oct". */
export function day(value: string | null | undefined) {
  if (!value) return '–'
  const d = new Date(value.slice(0, 10) + 'T12:00:00Z')
  return Number.isNaN(d.getTime())
    ? value.slice(0, 10)
    : d.toLocaleDateString(locale(), { day: 'numeric', month: 'short' })
}
/** A sync time as "14:07" today, else "27 Oct, 14:07", in Stockholm time. */
export function clock(iso: string, today: string) {
  const t = parseTimestamp(iso)
  if (Number.isNaN(t)) return '–'
  const d = new Date(t)
  const sameDay =
    new Intl.DateTimeFormat('sv-SE', { timeZone: 'Europe/Stockholm' }).format(
      d,
    ) === today
  return d.toLocaleString(locale(), {
    timeZone: 'Europe/Stockholm',
    ...(sameDay ? {} : { day: 'numeric', month: 'short' }),
    hour: '2-digit',
    minute: '2-digit',
  })
}
export { expTone } from './model'

/** Human-readable localized role label from a role code. */
export function prettyRole(code: string): string {
  return ROLE_NAMES[code]
    ? l(...ROLE_NAMES[code])
    : code.replace(/_/g, ' ').replace(/\b\w/g, (m) => m.toUpperCase())
}

/** Short experience summary from extracted ad facts, e.g. "1–3 yrs", "2+ yrs", "Junior (0–2 yrs)", "Senior". */
export function expLabel(facts?: Facts): string {
  if (
    facts?.years_min != null &&
    facts?.years_max != null &&
    facts.years_min !== facts.years_max
  )
    return l(
      `${facts.years_min}–${facts.years_max} yrs`,
      `${facts.years_min}–${facts.years_max} år`,
    )
  if (facts?.years != null && facts.years > 0)
    return l(`${facts.years}+ yrs`, `${facts.years}+ år`)
  if (facts?.experience_level === 'junior' || facts?.junior)
    return l('Junior (0–2 yrs)', 'Junior (0–2 år)')
  if (facts?.experience_level === 'senior' || facts?.senior) return 'Senior'
  return l('Experience not mentioned', 'Erfarenhet ej nämnd')
}

/** The days left to apply, or that the deadline has passed. */
export function left(days: number | null) {
  if (days == null) return ''
  if (days < 0) return l('Deadline passed', 'Sista dagen har passerat')
  if (days === 0) return l('Last day today', 'Sista dagen i dag')
  return days === 1 ? l('1 day', '1 dag') : l(`${days} days`, `${days} dagar`)
}
