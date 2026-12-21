/**
 * Pure employer intelligence types, stack relevance scoring, and formatting helpers.
 * Never presents heuristic skill overlap as a probability of employment.
 */
import { canonicalSkill } from './techMatch.ts'

export type EmployerIndexItem = {
  org: string
  name: string
  legal_name?: string | null
  domain?: string | null
  sector?: string
  business_model?: string
  industry?: string
  size_band?: string
  city?: string | null
  region?: string | null
  open: number
  open_pb?: number
  open_ats?: number
  open_links?: number
  ads_30d?: number
  ads_12m?: number
  ads_total?: number
  last_ad?: string | null
  hiring_status:
    'hiring_now' | 'historically_active' | 'contracts_only' | 'inactive'
  junior_open?: number
  junior_12m?: number
  junior_total?: number
  grad_12m?: number
  intern_12m?: number
  junior_share_12m?: number | null
  top_roles?: string[]
  top_skills?: string[]
  capabilities?: string[]
  fin_years?: number
  is_comparable_yoy?: boolean
  report_year?: number | null
  employees?: number | null
  emp_yoy_delta?: number | null
  emp_yoy_pct?: number | null
  revenue?: number | null
  rev_yoy_pct?: number | null
  profit_margin?: number | null
  is_workforce_growing?: boolean
  is_revenue_growing?: boolean
  ted_count?: number
  ted_12m?: number
  ted_direct?: number
  ted_framework?: number
  ted_buyers?: number
  ted_sek?: number | null
  last_award?: string | null
  shard_path: string
}

export type EmployerIndexFile = {
  schema_version: number
  as_of_date: string
  generated_at: string
  shard_count: number
  summary: {
    eligible_employers: number
    hiring_now: number
    historically_active_zero_open: number
    with_junior_history: number
    with_skills: number
    with_comparable_financials: number
    with_workforce_growth: number
    with_revenue_growth: number
    with_contracts: number
  }
  employers: EmployerIndexItem[]
}

export type EmployerFinancialYear = {
  year_end: string
  fiscal_year: number
  revenue: number | null
  profit: number | null
  employees: number | null
  profit_margin: number | null
  revenue_per_employee: number | null
  period_gap_days: number | null
  is_comparable_yoy: boolean
  revenue_yoy_pct: number | null
  employees_yoy_delta: number | null
  employees_yoy_pct: number | null
}

export type EmployerShardAward = {
  publication_number: string
  published_date: string | null
  contract_signed_date: string | null
  buyer: string | null
  title: string | null
  is_framework: boolean
  winners_on_notice: number
  value_kind: 'single_winner_award' | 'shared_notice_ceiling' | 'unavailable'
  value: number | null
  currency: string | null
  skills: string[]
}

export type EmployerShardDetail = {
  org: string
  name: string
  legal_name: string | null
  domain: string | null
  sector: string
  legal_form: string | null
  business_model: string
  business_model_source?: string
  industry: string
  sni_code: string | null
  sni_text: string | null
  sni_version?: string | null
  capabilities?: { capability: string; ads: number }[]
  size_band: string
  primary_municipality: string | null
  primary_region: string | null
  municipality_count: number
  hiring: {
    status: string
    open_total: number
    open_platsbanken: number
    open_career_board: number
    open_elsewhere: number
    ads_7d: number
    ads_30d: number
    ads_90d: number
    ads_12m: number
    ads_historical_total: number
    active_months_12m: number
    first_ad_date: string | null
    last_ad_date: string | null
    monthly: { month: string; ads: number; junior: number }[]
  }
  junior: {
    open_junior_count: number
    junior_ads_12m: number
    junior_ads_total: number
    graduate_ads_12m: number
    internship_ads_12m: number
    last_junior_ad_date: string | null
    junior_share_12m: number | null
    top_junior_roles: { role: string; count: number }[]
  }
  roles: { role: string; count: number }[]
  skills: {
    skill: string
    asked: number
    open: number
    last_asked: string | null
  }[]
  locations: { municipality: string; region: string | null; ads: number }[]
  financials: {
    latest_report_year: number | null
    years_available: number
    is_comparable_yoy: boolean
    latest_revenue: number | null
    latest_profit: number | null
    latest_employees: number | null
    profit_margin: number | null
    revenue_per_employee: number | null
    revenue_yoy_pct: number | null
    employees_yoy_delta: number | null
    employees_yoy_pct: number | null
    is_workforce_growing: boolean
    is_revenue_growing: boolean
    years: EmployerFinancialYear[]
  }
  contracts: {
    award_count: number
    awards_12m: number
    direct_single_winner_count: number
    framework_or_multi_winner_count: number
    distinct_buyers: number
    single_winner_sek_total: number | null
    last_award_date: string | null
    awards: EmployerShardAward[]
  }
  provenance: {
    as_of_date: string
    first_ad_date: string | null
    last_ad_date: string | null
    financial_years_count: number
    currency: string
  }
}

export type EmployerShardFile = {
  schema_version: number
  shard: string
  as_of_date: string
  employers: Record<string, EmployerShardDetail>
}

export type EmployerStackMatch = {
  matchedSkills: string[]
  overlapCount: number
  stackSize: number
  overlapRatio: number
  score: number
}

export function normalizeUserStack(rawSkills: string[]): string[] {
  const seen = new Set<string>()
  const out: string[] = []
  for (const raw of rawSkills) {
    const c = canonicalSkill(raw)
    if (!c) continue
    const key = c.toLowerCase()
    if (!seen.has(key)) {
      seen.add(key)
      out.push(c)
    }
  }
  return out
}

export function computeEmployerStackMatch(
  employerSkills: string[],
  userStack: string[],
  opts?: { openCount?: number; ads12m?: number; junior12m?: number },
): EmployerStackMatch {
  const cleanUser = normalizeUserStack(userStack)
  if (cleanUser.length === 0 || employerSkills.length === 0) {
    return {
      matchedSkills: [],
      overlapCount: 0,
      stackSize: cleanUser.length,
      overlapRatio: 0,
      score: 0,
    }
  }
  const empByKey = new Map<string, string>()
  for (const raw of employerSkills) {
    const c = canonicalSkill(raw) || raw
    const key = c.toLowerCase()
    if (!empByKey.has(key)) empByKey.set(key, c)
  }
  const matched: string[] = []
  for (const s of cleanUser) {
    const hit = empByKey.get(s.toLowerCase())
    if (hit) matched.push(hit)
  }
  const overlapCount = matched.length
  const overlapRatio = overlapCount / cleanUser.length
  // Evidence-weighted relevance: overlap ratio + bounded support from recent/open ads (never inflated by unrelated volume)
  const openBoost = Math.min(0.25, Math.log1p(opts?.openCount ?? 0) * 0.08)
  const histBoost = Math.min(0.15, Math.log1p(opts?.ads12m ?? 0) * 0.04)
  const score =
    overlapCount > 0
      ? Math.round((overlapRatio * 0.6 + openBoost + histBoost) * 100)
      : 0
  return {
    matchedSkills: matched,
    overlapCount,
    stackSize: cleanUser.length,
    overlapRatio,
    score,
  }
}

export function formatSekCompact(sek: number | null | undefined): string {
  if (sek == null || !Number.isFinite(sek)) return '—'
  const abs = Math.abs(sek)
  const sign = sek < 0 ? '−' : ''
  if (abs >= 1_000_000_000)
    return `${sign}${(abs / 1_000_000_000).toFixed(1)} mdr SEK`
  if (abs >= 1_000_000) return `${sign}${Math.round(abs / 1_000_000)} MSEK`
  if (abs >= 1_000) return `${sign}${Math.round(abs / 1_000)} kSEK`
  return `${sign}${Math.round(abs)} SEK`
}

export function formatPctSigned(ratio: number | null | undefined): string {
  if (ratio == null || !Number.isFinite(ratio)) return '—'
  const pct = Math.round(ratio * 100)
  return pct > 0 ? `+${pct}%` : `${pct}%`
}
