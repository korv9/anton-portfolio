/** Display names for the job assistant's marks, numbers and dates. */
import { currentLocale, l } from '../i18n'
import { type Facts, type Mine } from './data'
import { expTone, ROLE_NAMES } from './model'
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
export { expTone }

/** Human-readable localized role label from a role code. */
export function prettyRole(code: string): string {
  return ROLE_NAMES[code]
    ? l(...ROLE_NAMES[code])
    : code.replace(/_/g, ' ').replace(/\b\w/g, (m) => m.toUpperCase())
}

const OPPORTUNITY_NAMES: Record<
  NonNullable<Facts['opportunity']>,
  [string, string]
> = {
  internship: ['Internship', 'Praktik'],
  lia: ['LIA placement', 'LIA-praktik'],
  thesis: ['Thesis project', 'Examensarbete'],
  student_job: ['Student job', 'Studentjobb'],
  graduate_program: ['Graduate programme', 'Graduateprogram'],
  trainee: ['Trainee', 'Trainee'],
}
const LEVEL_WHY: Record<
  NonNullable<Facts['level_reason']>,
  [string, string]
> = {
  title: ['Stated in the job title.', 'Det står i jobbtiteln.'],
  programme: [
    'A trainee or graduate programme is a first job.',
    'Ett trainee- eller graduateprogram är ett första jobb.',
  ],
  years: [
    'Based on the years of experience the ad asks for.',
    'Bygger på hur många års erfarenhet annonsen kräver.',
  ],
  wording: [
    'The ad says it is looking for a junior.',
    'Annonsen skriver att den söker en junior.',
  ],
  context: [
    'Based on what the ad asks of you, such as a few years of experience or technical leadership.',
    'Bygger på vad annonsen kräver, till exempel några års erfarenhet eller tekniskt ledarskap.',
  ],
  ai: [
    'Estimated by a language model from the ad text, so it can be wrong.',
    'Uppskattad av en språkmodell utifrån annonstexten, så den kan vara fel.',
  ],
  open_levels: [
    'The ad is open to more than one level.',
    'Annonsen är öppen för fler än en nivå.',
  ],
}

/** Why the ad has its level, in a sentence or two; null for a release that does not say. */
export function levelWhy(facts?: Facts): string | null {
  const tone = expTone(facts)
  const why =
    tone === 'student'
      ? l(
          'The job title says it is for students.',
          'Jobbtiteln säger att den är för studenter.',
        )
      : facts?.level_reason
        ? l(...LEVEL_WHY[facts.level_reason])
        : tone === 'none'
          ? l(
              'The ad does not say enough about the level.',
              'Annonsen säger inte tillräckligt om nivån.',
            )
          : null
  if (!why || !facts?.graduate || tone === 'student') return why
  const words = facts.graduate_quote
  return `${why} ${
    words
      ? l(
          `Open to new graduates: the ad says “${words}”.`,
          `Öppet för nyexade: annonsen säger ”${words}”.`,
        )
      : l('New graduates are welcome.', 'Nyexaminerade är välkomna.')
  }`
}

/** Short experience summary from extracted ad facts, e.g. "1–3 yrs", "2+ yrs", "Junior (0–2 yrs)", "Senior". */
export function expLabel(facts?: Facts): string {
  if (facts && expTone(facts) === 'student')
    return l(...OPPORTUNITY_NAMES[facts.opportunity!])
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
  if (facts?.experience_level === 'junior')
    return l('Junior (0–2 yrs)', 'Junior (0–2 år)')
  if (facts?.experience_level === 'mid') return l('Mid-level', 'Mellannivå')
  if (facts?.experience_level === 'senior') return 'Senior'
  return l('Experience not mentioned', 'Erfarenhet ej nämnd')
}

/** The days left to apply, or that the deadline has passed. */
export function left(days: number | null) {
  if (days == null) return ''
  if (days < 0) return l('Deadline passed', 'Sista dagen har passerat')
  if (days === 0) return l('Last day today', 'Sista dagen i dag')
  return days === 1 ? l('1 day', '1 dag') : l(`${days} days`, `${days} dagar`)
}
