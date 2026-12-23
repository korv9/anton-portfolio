/**
 * Visitor preferences for "New jobs matching your stack" on Overview and across the Jobs board:
 * persisted in localStorage for guests and synced to /api/jobs/preferences for signed-in users.
 */
import { stackOf } from './stack.ts'

export const MATCH_WINDOWS = ['1', '7', '30'] as const
export type MatchWindow = (typeof MATCH_WINDOWS)[number]

export type UserPreferences = {
  stack: string[]
  /** Municipality, county ("Stockholms län"), "sverige", or "" (Stockholms län default). */
  place: string
  /** LEVELS of query.ts, comma-separated. */
  level: string
  /** Role keys of roles.ts, comma-separated. */
  role: string
  work: string
  graduate: string
  no_clearance: string
  /** Published date window in Stockholm calendar days: '1' (Today), '7' (Last 7 days), '30' (Last 30 days). */
  window: MatchWindow
  /** What the visitor did with Quick Setup on the mobile map; kept on this device only. */
  setup: '' | 'done' | 'skipped'
}

export const DEFAULT_PREFERENCES: UserPreferences = {
  stack: [],
  place: '',
  level: '',
  role: '',
  work: '',
  graduate: '',
  no_clearance: '',
  window: '7',
  setup: '',
}

/** The saved choices that filter the map. */
export const PREF_FILTERS = [
  'role',
  'level',
  'place',
  'work',
  'graduate',
  'no_clearance',
] as const

/** New graduates were a level before 3.12.1 and are a filter of their own now. Levels chosen beside it
 * are dropped, since the two filters are combined and would hide jobs the choice used to show. */
export const splitGraduate = (level: string, graduate?: string) =>
  level.split(',').includes('graduate')
    ? { level: '', graduate: '1' }
    : { level, graduate: graduate === '1' ? '1' : '' }

export const hasSavedFilters = (p: UserPreferences) =>
  PREF_FILTERS.some((k) => p[k])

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
    role: typeof raw.role === 'string' ? raw.role.trim() : '',
    work: typeof raw.work === 'string' ? raw.work.trim() : '',
    ...splitGraduate(
      typeof raw.level === 'string' ? raw.level.trim() : '',
      raw.graduate,
    ),
    no_clearance: raw.no_clearance === '1' ? '1' : '',
    window: win,
    setup: raw.setup === 'done' || raw.setup === 'skipped' ? raw.setup : '',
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
