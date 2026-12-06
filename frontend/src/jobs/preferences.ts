/**
 * Visitor preferences for "New jobs matching your stack" on Overview and across the Jobs board:
 * persisted in localStorage for guests and synced to /api/jobs/preferences for signed-in users.
 */
import type { Feature } from './model.ts'
import { stackOf } from './stack.ts'

export const MATCH_WINDOWS = ['1', '7', '30'] as const
export type MatchWindow = (typeof MATCH_WINDOWS)[number]

export type UserPreferences = {
  stack: string[]
  /** Municipality, county ("Stockholms län"), "sverige", or "" (Stockholms län default). */
  place: string
  /** Experience filter: "", "early_career", "up_to_3", "junior", or "not_senior". */
  level: string
  role: string
  work: string
  no_clearance: string
  /** Published date window in Stockholm calendar days: '1' (Today), '7' (Last 7 days), '30' (Last 30 days). */
  window: MatchWindow
}

export const DEFAULT_PREFERENCES: UserPreferences = {
  stack: [],
  place: '',
  level: '',
  role: '',
  work: '',
  no_clearance: '',
  window: '7',
}

export const PREFS_KEY = 'job-assistant-preferences'
export const STACK_KEY = 'job-assistant-stack'

export function normalizePreferences(
  raw: Partial<UserPreferences> | null | undefined,
): UserPreferences {
  if (!raw || typeof raw !== 'object') return { ...DEFAULT_PREFERENCES }
  const stack = Array.isArray(raw.stack)
    ? [...new Set(raw.stack.map((s) => String(s).trim()).filter(Boolean))]
    : []
  const win =
    raw.window === '1' || raw.window === '7' || raw.window === '30'
      ? raw.window
      : '7'
  return {
    stack,
    place: typeof raw.place === 'string' ? raw.place.trim() : '',
    level: typeof raw.level === 'string' ? raw.level.trim() : '',
    role: typeof raw.role === 'string' ? raw.role.trim() : '',
    work: typeof raw.work === 'string' ? raw.work.trim() : '',
    no_clearance: raw.no_clearance === '1' ? '1' : '',
    window: win,
  }
}

export function readLocalPreferences(): UserPreferences {
  try {
    const raw = localStorage.getItem(PREFS_KEY)
    if (raw) {
      const parsed = normalizePreferences(JSON.parse(raw))
      // Keep backward compatibility if legacy stack key has values and prefs stack is empty.
      if (!parsed.stack.length) {
        const legacy = localStorage.getItem(STACK_KEY)
        if (legacy) parsed.stack = stackOf(legacy)
      }
      return parsed
    }
    const legacy = localStorage.getItem(STACK_KEY)
    if (legacy) return { ...DEFAULT_PREFERENCES, stack: stackOf(legacy) }
  } catch {
    /* Storage refused (private window): fall back to defaults. */
  }
  return { ...DEFAULT_PREFERENCES }
}

export function writeLocalPreferences(prefs: UserPreferences) {
  const clean = normalizePreferences(prefs)
  try {
    localStorage.setItem(PREFS_KEY, JSON.stringify(clean))
    if (clean.stack.length)
      localStorage.setItem(STACK_KEY, clean.stack.join(','))
    else localStorage.removeItem(STACK_KEY)
  } catch {
    /* Storage refused (private window). */
  }
}

/** Public demo profile: Python, SQL, Power BI (or available catalogue skills), Stockholm, 0-3 years. */
export function demoPreferences(catalogue: Feature[]): UserPreferences {
  const names = new Set(catalogue.map((f) => f.name))
  const preferred = ['Python', 'SQL', 'Power BI', 'Databricks', 'dbt']
  const picked = preferred
    .filter((s) => !names.size || names.has(s))
    .slice(0, 3)
  const fallback =
    picked.length > 0 ? picked : catalogue.slice(0, 3).map((f) => f.name)
  return {
    ...DEFAULT_PREFERENCES,
    stack: fallback.length ? fallback : ['Python', 'SQL'],
    place: 'Stockholm',
    level: 'up_to_3',
    window: '7',
  }
}
