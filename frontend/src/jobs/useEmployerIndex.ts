/**
 * Shared cached O(1) lookup for `employers/index.json` keyed strictly by verified Swedish
 * organisation_number (zero fuzzy matching). Enables instant contextual Employer Brick rendering
 * without waiting for detail shards or risking stale data on rapid ad switching.
 */
import { useMemo } from 'react'
import { loaded, useJson } from '../useJson'
import type { EmployerIndexFile, EmployerIndexItem } from './employerMatch'

export function normalizeOrgNumber(raw?: string | null): string | null {
  if (!raw) return null
  const clean = raw.trim().replace(/[^0-9]/g, '')
  return clean.length === 10 ? clean : null
}

export function useEmployerIndex(): {
  index: EmployerIndexFile | undefined
  byOrg: Map<string, EmployerIndexItem>
  loading: boolean
} {
  const file = useJson<EmployerIndexFile>('job-assistant/employers/index.json')
  const index = loaded(file)
  const byOrg = useMemo(() => {
    const map = new Map<string, EmployerIndexItem>()
    if (!index) return map
    for (const item of index.employers) {
      const key = normalizeOrgNumber(item.org) ?? item.org
      map.set(key, item)
    }
    return map
  }, [index])
  return { index: index ?? undefined, byOrg, loading: file === null }
}

export function useEmployerSummary(orgNumber?: string | null): {
  item: EmployerIndexItem | undefined
  loading: boolean
} {
  const { byOrg, loading } = useEmployerIndex()
  const key = normalizeOrgNumber(orgNumber)
  const item = key ? byOrg.get(key) : undefined
  return { item, loading: Boolean(key) && loading }
}
