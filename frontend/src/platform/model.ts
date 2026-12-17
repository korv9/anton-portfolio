import { useEffect, useState } from 'react'
import { l, currentLocale } from '../i18n'
import { setHashParams } from '../router'

export type Column = {
  name: string
  type: string
  nullable: boolean | null
  description: string
  key: boolean
  null_line?: number | null
}
export type Table = {
  name: string
  layer: string
  schema: string
  materialization: string
  description: string
  path: string
  sample_rows?: number
  rows: number | null
  updated_at: string | null
  upstream: string[]
  sources: string[]
  columns: Column[]
}
export type Test = {
  dependencies?: string[]
  name: string
  table: string
  column: string | null
  status: string
  severity: string
  failures: number | null
  at: string | null
  description: string
}
type Coverage = {
  open_jobs: number
  employers: number
  sources: {
    name: string
    jobs: number
    exclusive: number
    overlap: number
    employers: number
  }[]
  ats: Record<string, number>
}
type Rates = Record<string, Record<string, number>>
export type Catalog = {
  version: 1
  dataset: string
  commit?: string | null
  generated_at: string
  release: string | null
  tables: Table[]
  tests: Test[]
  coverage: Coverage | null
  last_ad_seen?: string | null
  source_log?: Record<string, Omit<Stage, 'step' | 'duration_seconds'>>
  null_rates?: Rates
  history?: {
    at: string
    release: string
    rows: Record<string, number | null>
    coverage: Coverage | null
    test_counts?: Record<string, Record<string, number>>
    changes: string[][]
    null_rates: Rates
  }[]
}
export type Profile = {
  nulls: number
  distinct: number
  min?: number | string
  max?: number | string
  avg?: number
  median?: number
  empty?: number
  avg_length?: number
  max_length?: number
  frequencies?: { value: string; count: number }[]
}
export type Detail = {
  dataset: string
  profiles: Record<string, Profile>
  profile_rows: number
  sample: Record<string, unknown>[]
  method: string
}
export type Stage = {
  step: string
  status: string
  started_at: string
  completed_at: string
  duration_seconds: number
  source?: string
  metrics?: Record<string, number>
  failure_reason?: string
  last_success_at?: string
}
export type Run = {
  id: string
  attempt: number
  workflow: string
  trigger: string
  sha: string
  status: string
  started_at: string
  completed_at: string
  duration_seconds: number
  release?: string
  published_at?: string
  cursor?: string
  previous_cursor?: string
  metrics: Record<string, number>
  stages: Stage[]
  tests: Record<string, number>
  failures: {
    name: string
    table?: string
    column?: string
    status: string
    failures?: number
  }[]
}
export type Navigate = (
  params: Record<string, string>,
  replace?: boolean,
) => void
export const repo = 'https://github.com/korv9/anton-portfolio'
export const local = import.meta.env.VITE_DELIVERY_MODE === 'local'
export const base = local
  ? '/data/status/'
  : 'https://data.antonernstsson.com/status/'
export const folder = (catalog: Catalog) =>
  base + 'platform/' + encodeURIComponent(catalog.dataset) + '/'
export const unknown = () => l('Unknown', 'Okänt')
export function fmt(v: unknown) {
  return v == null
    ? '—'
    : typeof v === 'number'
      ? v.toLocaleString(currentLocale() === 'sv' ? 'sv-SE' : 'en-GB', {
          maximumFractionDigits: 2,
        })
      : typeof v === 'object'
        ? JSON.stringify(v)
        : String(v)
}
export const date = (v?: string | null) =>
  v && Number.isFinite(Date.parse(v))
    ? new Date(v).toISOString().slice(0, 16).replace('T', ' ') + ' UTC'
    : '—'
export const problem = (status: string) =>
  [
    'error',
    'failure',
    'fail',
    'failed',
    'cancelled',
    'degraded',
    'warning',
    'warn',
    'time_budget_exceeded',
    'skipped_budget',
    'partial_success',
    'partial',
  ].includes(status)
export function quality(tests: Test[]) {
  if (tests.some((t) => ['fail', 'error'].includes(t.status))) return 'fail'
  if (tests.some((t) => t.status === 'warn')) return 'warn'
  return tests.length && tests.every((t) => t.status === 'pass')
    ? 'pass'
    : 'unknown'
}
export function navigate(params: URLSearchParams): Navigate {
  return (patch, replace) => {
    const next = new URLSearchParams(params)
    if ('view' in patch || 'table' in patch)
      for (const k of [
        'attempt',
        'compare',
        'find',
        'field',
        'tab',
        'column',
        'test',
        'source',
        'stage',
        'stageFilter',
        'run',
        'id',
        'node',
      ])
        next.delete(k)
    for (const [k, v] of Object.entries(patch))
      if (v) next.set(k, v)
      else next.delete(k)
    setHashParams('#platform', next, !replace)
  }
}
export const layers = ['bronze', 'silver', 'gold', 'published']
export function useFile<T>(url: string, valid?: (data: T) => boolean) {
  const [state, set] = useState<{ url: string; value: T | null }>()
  useEffect(() => {
    if (!url) return
    const c = new AbortController()
    fetch(url, { signal: c.signal, cache: 'no-cache' })
      .then(async (r) => {
        if (!r.ok) throw Error()
        const value = await r.json()
        if (!value || (valid && !valid(value))) throw Error()
        if (!c.signal.aborted) set({ url, value })
      })
      .catch(() => {
        if (!c.signal.aborted) set({ url, value: null })
      })
    return () => c.abort()
  }, [url])
  return state?.url === url ? state.value : undefined
}
export function related(tables: Table[], name: string, up: boolean) {
  const seen = new Set([name])
  for (const key of seen)
    for (const t of tables) {
      if (up && t.name === key) for (const p of t.upstream) seen.add(p)
      if (!up && t.upstream.includes(key)) seen.add(t.name)
    }
  seen.delete(name)
  return [...seen]
}
