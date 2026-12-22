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
export type Intelligence = {
  schema: 1
  dataset: string
  reconciliation: {
    sources: {
      source: string
      total_rows: number
      store_rows: number
      open_rows: number
      open_relevant_rows: number
      canonical_open_it: number
      canonical_primary_owner: number
      exclusive_open_it: number
      reasons: Record<string, number>
    }[]
    summary: {
      dim_job_open_it: number
      dim_platsbanken_open_it: number
      dim_external_only_open_it: number
      platsbanken_store_open_non_dup: number
      platsbanken_same_source_canonical_merges: number
      platsbanken_open_exact_duplicates: number
      expected_published_total: number
    }
  }
  source_intelligence: {
    catalog: { id: string; name: string; kind: string }[]
    overlap_matrix: {
      source_a: string
      source_b: string
      shared_jobs: number
      pct_of_a: number
    }[]
    windows: Record<
      string,
      {
        source: string
        total_listings: number
        unique_canonical_jobs: number
        exclusive_jobs: number
        first_finder_count: number
        first_finder_share: number | null
        median_latency_hours: number | null
        data_quality_avg: number | null
        run_success_rate: number | null
        error_rate: number | null
      }[]
    >
    discovery_funnel: {
      availability?: string
      provider: string | null
      day: string | null
      queries_last_run: number | null
      used_month: number | null
      monthly_cap: number
      remaining_budget: number | null
      total_candidates: number | null
      detected_boards: number | null
      net_new_boards?: number | null
      verified_boards: number | null
      active_boards: number | null
      canonical_open_it_jobs: number | null
      exclusive_open_it_jobs: number | null
    }
    jsearch_budget?: {
      availability: string
      month: string | null
      monthly_cap: number
      used_month: number | null
      remaining_budget: number | null
      requests_last_run: number | null
      skip_reason: string | null
    }
  }
  employer_coverage: {
    summary: {
      total_registered: number
      verified_org_number: number
      unresolved_name_only: number
      corporate_eligible: number
      public_sector: number
      with_scb: number
      with_sni: number
      with_domain: number
      with_ats_board: number
      with_active_jobs: number
      with_historical_jobs: number
      with_annual_reports: number
      corporate_annual_report_pct: number | null
      with_ted_contracts: number
    }
    by_sector: {
      sector: string
      total: number
      with_org_num: number
      with_scb: number
      with_sni: number
      with_domain: number
      with_ats: number
      with_active_jobs: number
      with_historical_jobs: number
      with_annual_reports: number
      with_ted: number
    }[]
    opportunities: {
      org_number: string
      name: string | null
      sector: string
      sni_text: string | null
      hq_city: string | null
      open_ads: number
      historical_ads: number
      ted_awards: number
      has_domain: boolean
      has_ats: boolean
      has_annual_report: boolean
      missing: string[]
      priority_score: number
    }[]
    identity_quality?: {
      verified_org_number: number
      luhn_valid_org_number: number
      malformed_org_number: number
      unresolved_name_only: number
      ats_boards_total: number
      ats_boards_linked: number
      ats_boards_unlinked: number
      ats_link_rate_pct: number | null
      active_overrides: number
      ats_unlinked_outcomes: Record<string, number>
    }
    cross_domain_matrix?: {
      total_registered: number
      resolved_total: number
      unresolved_name_only: number
      buckets: {
        id: string
        label: string
        has_jobs: boolean
        has_financials: boolean
        has_contracts: boolean
        count: number
        pct_of_resolved: number | null
      }[]
      intersections: {
        id: string
        label: string
        count: number
        pct_of_resolved: number | null
      }[]
    }
    brick_availability?: {
      open_jobs: number
      with_org_number: number
      with_employer_brick: number
      coverage_pct: number | null
      by_source: {
        source: string
        open_jobs: number
        with_org_number: number
        with_employer_brick: number
        coverage_pct: number | null
      }[]
    }
    classification_quality?: {
      total_employers: number
      business_model_classified: number
      business_model_pct: number | null
      industry_classified: number
      industry_pct: number | null
      size_band_classified: number
      size_band_pct: number | null
      capabilities_observed: number
      capabilities_pct: number | null
      by_business_model: Record<string, number>
      by_business_model_source: Record<string, number>
    }
    identity_review_queue?: {
      source: string
      employer_name: string
      open_jobs: number
      sample_job_id: string | null
      reason: string
      suggested_action: string
    }[]
  }
  ats_health: {
    categories: Record<string, number>
    completeness?: Record<string, number>
    completeness_evidence?: Record<string, number>
    grain_summary?: {
      polled_boards: number
      verified_boards: number
      active_boards: number
      empty_boards: number
      failed_boards: number
      boards_with_org_number: number
      employers_with_current_ats_board: number
    }
    providers: {
      system: string
      monitored: number
      verified: number
      active: number
      empty: number
      failed: number
      complete?: number
      partial?: number
      likely_truncated?: number
      unknown?: number
      positions: number
      relevant_positions: number
      exclusive_jobs: number
    }[]
    boards: {
      board: string
      system: string
      employer: string | null
      org_number: string | null
      sources: string[]
      status: string
      category: string
      failure_category?: string | null
      completeness?: string
      completeness_evidence?: string | null
      limitation_reason?: string | null
      recovery_strategy?: string | null
      positions: number | null
      previous_valid_positions?: number | null
      relevant_positions: number
      exclusive_jobs: number
      consecutive_failures: number
      last_error_status: number | null
      last_complete_at: string | null
      last_checked_at: string | null
    }[]
  }
  annual_reports: {
    progress: {
      processed_archives: number
      remaining_archives: number | null
      total_archives: number | null
      latest_available: string | null
      latest_committed: string | null
      files_read_last_run: number | null
      bytes_received_last_run: number | null
      duration_seconds: number | null
      estimated_runs_remaining: number | null
      newly_followed_unscanned: number | null
      matched_organisations: number
      status: string | null
    }
    years: {
      year: number
      organisations: number
      revenue_count: number
      profit_count: number
      employees_count: number
    }[]
    employer_matrix: {
      org_number: string
      name: string | null
      sector: string
      eligible: boolean
      open_ads: number
      years: Record<string, boolean | null>
    }[]
  }
  quality_diagnostics: {
    id: string
    label: string
    count: number
    kind: string
    samples?: string[]
  }[]
  geographic_quality?: {
    summary: {
      active_ads: number
      municipality_resolved: number
      municipality_pct: number
      county_only: number
      remote: number
      nationwide: number
      unresolved: number
    }
    by_source: {
      source: string
      active_ads: number
      municipality_resolved: number
      municipality_pct: number
      county_only: number
      remote: number
      nationwide: number
      unresolved: number
    }[]
  }
  classification_quality?: {
    classifier_version: string
    taxonomy_skill_count: number
    active_ads: number
    overview: {
      role_classified_pct: number
      role_rule_pct: number
      role_ml_fallback_pct: number
      seniority_classified_pct: number
      work_mode_classified_pct: number
      junior_eligible_pct: number
    }
    work_mode_breakdown: Record<string, number>
    by_source: {
      source: string
      active_ads: number
      full_text_pct: number
      role_pct: number
      ml_fallback_pct: number
      seniority_pct: number
      work_mode_pct: number
      junior_pct: number
    }[]
    benchmark?: {
      status: string
      split: string
      label_type: string
      threshold: number
      train_rows: number
      test_rows: number
      train_orgs: number
      test_orgs: number
      employer_overlap: number
      models: Record<
        string,
        {
          coverage_pct: number
          accuracy_pct: number
          precision_macro_pct: number
          recall_macro_pct: number
          f1_macro_pct: number
          fallback_count?: number
          fallback_accuracy_pct?: number | null
        }
      >
    } | null
  }
  statistical_monitors?: {
    generated_at?: string
    observations_recorded?: number
    summary: Record<'ok' | 'warn' | 'critical' | 'insufficient_history', number>
    checks: {
      id: string
      metric: string
      domain?: string
      observed: number | null
      unit?: string
      expected_low: number | null
      expected_high: number | null
      method: string
      status: 'ok' | 'warn' | 'critical' | 'insufficient_history'
      history_count: number
      min_history?: number
      note?: string | null
    }[]
  }
  historical_coverage?: {
    generated_at?: string
    notes?: string[]
    sources: {
      source: string
      domain?: string
      start_date: string | null
      end_date: string | null
      cadence?: string
      point_in_time: string
      ml_readiness_note: string
    }[]
  }
  job_growth?: {
    availability: string
    snapshots_recorded: number
    current_open_it?: number
    windows: Record<
      string,
      {
        availability: string
        reason?: string
        opening_ts?: string | null
        closing_ts?: string | null
        opening_active?: number
        added_existing_sources?: number
        added_newly_discovered_sources?: number
        reopened?: number
        removed_confirmed_closed?: number
        removed_expired?: number
        removed_dedup_merge?: number
        removed_source_unavailable?: number
        removed_reclassified_or_other?: number
        closing_active?: number
        net_change?: number
        unexplained_diff?: number
      }
    >
  }
  discovery?: {
    availability: string
    day: string | null
    overview: {
      total_employers: number
      intermediaries: number
      with_domain: number
      with_high_confidence_domain: number
      with_ats_detected: number
      with_ats_verified: number
      with_ats_active: number
      ready_for_career_probe: number
      eligible_for_career_probe_now?: number
      needs_web_discovery: number
      shared_portals_rejected: number
    } | null
    queue?: {
      total_ready: number
      eligible_now: number
      in_cooldown: number
      processed_today: number
      probed_today_total: number
      orgs_probed_last_run: number | null
      boards_found_last_run: number | null
      last_run_at: string | null
      estimated_runs_remaining: number | null
    } | null
    unsupported_patterns?: Record<string, number>
    custom_career_pages?: {
      supported_pages_total: number
      supported_active_pages: number
      unsupported_employers_total: number
      supported_patterns: {
        pattern: string
        pages: number
        active_pages: number
        positions: number
        open_it_jobs: number
        exclusive_open_it_jobs: number
      }[]
    }
    attribution_reconciliation?: {
      monitored_boards_total: number
      employers_attributed_total: number
      boards_without_org_number_total: number
      live_positions_total: number
      carried_forward_positions_total: number
      reported_raw_positions_total: number
      unexplained_position_delta: number
    }
    funnel: {
      stage: string
      label: string
      count: number
      pct: number | null
    }[]
    methods: {
      method: string
      count: number
      employers_attributed?: number
      monitored_boards?: number
      boards_with_org_number?: number
      boards_without_org_number?: number
      verified_boards?: number
      active_boards?: number
      live_positions?: number
      carried_forward_positions?: number
      raw_positions?: number
      open_it_jobs?: number
      exclusive_open_it_jobs?: number
      credits_used?: number
    }[]
    employers: {
      org_number: string
      name: string | null
      hq_city: string | null
      domain: string | null
      domain_confidence: string | null
      domain_source: string | null
      ats_board: string | null
      ats_system: string | null
      discovery_method: string | null
      lifecycle_state: string
      health_state: string
      failure_category: string | null
      career_page_pattern?: string | null
      queue_status?: string | null
      next_eligible_at?: string | null
      attempt_count?: number
      is_intermediary: boolean
      is_public_sector: boolean
      open_ads: number
      historical_ads: number
      ted_awards: number
      priority_score: number
      priority_tier: string
      priority_reasons: string[]
      next_step: string
      last_checked_at: string | null
    }[]
  }
  contract_intelligence?: {
    inventory: {
      resolved_awards: number
      distinct_notices: number
      distinct_suppliers: number
      eforms_pct: number | null
      with_decision_date_pct: number | null
      with_signed_date_pct: number | null
      with_value_count: number
      framework_pct: number | null
      single_winner_direct_count: number
    }
    match_distribution: {
      total_matches: number
      tiers: Record<string, number>
      strong_with_skills_pct: number | null
      avg_competing_contracts: number | null
    }
    event_study: {
      status: string
      anchor_date?: string
      sources_used?: string[]
      window_start?: string
      window_end?: string
      complete_60d_days?: number
      funnel?: { stage: string; label: string; count: number }[]
      post_award_rates?: {
        eligible_60d: number
        rate_7d_pct: number | null
        rate_14d_pct: number | null
        rate_30d_pct: number | null
        rate_60d_pct: number | null
        junior_60d_pct: number | null
        eligible_90d: number
        rate_90d_pct: number | null
        junior_90d_pct: number | null
      }
      timeline?: {
        window: string
        events: number
        with_ad: number
        rate_pct: number | null
      }[]
      matched_controls?: {
        cohort: string
        events: number
        employers: number
        treated_60d_pct: number | null
        control_60d_pct: number | null
        diff_pp: number | null
        ci95_low_pp: number | null
        ci95_high_pp: number | null
        p_value: number | null
        placebo_diff_pp: number | null
      }[]
      ml_readiness?: {
        verdict: string
        eligible_60d_events: number
        positive_60d_events: number
        positive_employers: number
        complete_60d_days: number
        summary: string
      }
    }
    top_suppliers: {
      org_number: string
      name: string | null
      awards: number
      active_it_jobs: number
      historical_it_jobs: number
      strong_matches: number
      has_financials: boolean
    }[]
  }
  contract_coverage?: {
    availability: string
    invocation_id?: string | null
    by_layer: {
      layer: string
      models: number
      enforced_contracts: number
      explicit_types_complete: number
      columns_physical: number
      columns_typed: number
      models_with_key_tests: number
      models_with_relationship_tests: number
      models_with_reconciliation_tests: number
    }[]
    tests?: {
      defined_total: number
      executed: number
      pass: number
      warn: number
      fail: number
      error: number
      skipped: number
      not_evaluated: number
    } | null
    boundaries?: {
      raw_contracts_total: number
      raw_contracts_fixed: number
      raw_contracts_inferred: number
      raw_structural_contracts: number
      delivery_files_total: number
      delivery_schemas_total: number
      delivery_checks_total: number
    }
  }
  schema_drift?: {
    status: string
    baseline_dataset?: string | null
    baseline_updated_at?: string | null
    models_compared: number
    breaking_count: number
    additive_count: number
    changes: {
      model: string
      column: string | null
      change: string
      severity: string
      before: string | null
      after: string | null
    }[]
  }
  quarantine_summary?: {
    availability: string
    total_quarantined: number
    last_24h: number
    last_7d: number
    latest_at: string | null
    by_source: Record<string, number>
    by_severity: Record<string, number>
    by_category: Record<string, number>
  }
  layer_reconciliation?: {
    stages: {
      layer: string
      relation: string
      grain: string
      rows: number | null
      delta_vs_gold_open_it?: number | null
      delta_reason?: string | null
    }[]
  }
  source_health?: Record<
    string,
    {
      role: string
      execution_outcome: string
      health: string
      freshness: string
      cadence_hours: number
      last_collection_at: string | null
      last_full_success_at: string | null
      reason_code: string | null
      completeness?: {
        current: number
        total: number | null
        unit: string
        pct: number | null
        status: string
        truncated_boards?: number
      } | null
    }
  >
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
  cache_reason?: string
  last_success_at?: string
  last_collection_at?: string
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
    'critical',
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
