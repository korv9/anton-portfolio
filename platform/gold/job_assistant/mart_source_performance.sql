-- Gold: Source Intelligence — coverage, exclusivity, discovery latency, pairwise overlap,
-- data quality, run reliability and estimated cost per exclusive job across 7d, 30d and all-time.
{{ config(materialized='table') }}
with windows as (
    select '7d' as window_label, 7 as days
    union all select '30d', 30
    union all select 'all', 36500
),
unit_costs as (
    select 'platsbanken' as source, 0.0::double as cost_per_run
    union all select 'job_links', 0.0::double
    union all select 'ats', 0.0::double
    union all select 'jsearch', 0.0::double
    union all select 'web_discovery', 0.0::double
),
refs as (
    select
        r.canonical_job_id,
        r.source,
        r.external_job_id,
        cast(r.first_seen_at as timestamp) as exact_first_seen_ts,
        try_cast(left(c.published_at, 19) as timestamp) as pub_ts,
        coalesce(r.first_seen_date, try_cast(left(c.first_seen_at, 10) as date)) as obs_date,
        c.source_count,
        c.data_quality_score
    from {{ ref('fact_job_ad') }} as r
    join {{ ref('int_canonical_jobs') }} as c using (canonical_job_id)
    where r.canonical_job_id is not null
      and c.data_it
),
first_finder as (
    -- Compare at calendar-day granularity first so date-only sources (ATS/Links) do not
    -- artificially beat timestamped sources (Platsbanken) at 00:00:00 on the same day.
    select
        canonical_job_id,
        source as first_source
    from refs
    qualify row_number() over (
        partition by canonical_job_id
        order by obs_date asc nulls last, exact_first_seen_ts asc nulls last, source asc
    ) = 1
),
windowed_refs as (
    select
        w.window_label,
        r.*,
        (ff.first_source = r.source) as is_first_finder,
        case
            when r.pub_ts is not null and r.exact_first_seen_ts is not null
                 and r.exact_first_seen_ts >= r.pub_ts
            then date_diff('minute', r.pub_ts, r.exact_first_seen_ts) / 60.0
        end as latency_hours
    from windows as w
    join refs as r
      on w.window_label = 'all'
      or r.obs_date >= current_date - cast(w.days as integer)
    left join first_finder as ff using (canonical_job_id)
),
per_source as (
    select
        window_label,
        source,
        count(*)::bigint as total_listings,
        count(distinct canonical_job_id)::bigint as unique_canonical_jobs,
        count(distinct canonical_job_id) filter (where source_count = 1)::bigint as exclusive_jobs,
        count(distinct canonical_job_id) filter (where is_first_finder)::bigint as first_finder_count,
        round(
            count(distinct canonical_job_id) filter (where is_first_finder)::double
            / nullif(count(distinct canonical_job_id), 0),
            4
        ) as first_finder_share,
        round(median(latency_hours), 2) as median_discovery_latency_hours,
        round(avg(data_quality_score), 3) as data_quality_avg
    from windowed_refs
    group by 1, 2
),
distinct_pairs as (
    select distinct window_label, canonical_job_id, source
    from windowed_refs
),
pair_counts as (
    select
        a.window_label,
        a.source as source_a,
        b.source as source_b,
        count(*)::bigint as shared_jobs
    from distinct_pairs as a
    join distinct_pairs as b
      on a.window_label = b.window_label
     and a.canonical_job_id = b.canonical_job_id
     and a.source <> b.source
    group by 1, 2, 3
),
overlap_json as (
    select
        p.window_label,
        p.source_a as source,
        cast(map_from_entries(list(struct_pack(
            k := p.source_b,
            v := round(p.shared_jobs::double / nullif(s.unique_canonical_jobs, 0), 4)
        ))) as json)::varchar as overlap_matrix_json
    from pair_counts as p
    join per_source as s
      on s.window_label = p.window_label and s.source = p.source_a
    group by 1, 2
),
mapped_runs as (
    select
        case
            when source_id = 'jobtech_jobstream' then 'platsbanken'
            when source_id = 'jobtech_links' then 'job_links'
            when source_id = 'ats_boards' then 'ats'
            else source_id
        end as source,
        run_day,
        outcome
    from {{ ref('int_source_runs') }}
),
run_stats as (
    select
        w.window_label,
        r.source,
        count(*)::bigint as total_runs,
        round(count(*) filter (where r.outcome in ('succeeded', 'partial_success', 'skipped_cached', 'skipped_disabled'))::double / nullif(count(*), 0), 4) as run_success_rate,
        round(count(*) filter (where r.outcome in ('failed', 'degraded'))::double / nullif(count(*), 0), 4) as error_rate
    from windows as w
    join mapped_runs as r
      on w.window_label = 'all'
      or r.run_day >= current_date - cast(w.days as integer)
    group by 1, 2
)
select
    cast(s.window_label as varchar) as window_label,
    cast(s.source as varchar) as source,
    cast(s.total_listings as bigint) as total_listings,
    cast(s.unique_canonical_jobs as bigint) as unique_canonical_jobs,
    cast(s.exclusive_jobs as bigint) as exclusive_jobs,
    cast(s.first_finder_count as bigint) as first_finder_count,
    cast(coalesce(s.first_finder_share, 0.0) as double) as first_finder_share,
    cast(s.median_discovery_latency_hours as double) as median_discovery_latency_hours,
    cast(coalesce(o.overlap_matrix_json, '{}') as varchar) as overlap_matrix_json,
    cast(coalesce(s.data_quality_avg, 0.0) as double) as data_quality_avg,
    cast(rs.run_success_rate as double) as run_success_rate,
    cast(rs.error_rate as double) as error_rate,
    cast(
        case
            when s.exclusive_jobs > 0 then round((coalesce(rs.total_runs, 0) * coalesce(uc.cost_per_run, 0.0)) / s.exclusive_jobs, 4)
            else null
        end as double
    ) as estimated_cost_per_exclusive_job
from per_source as s
left join overlap_json as o using (window_label, source)
left join run_stats as rs using (window_label, source)
left join unit_costs as uc using (source)
order by
    case s.window_label when '7d' then 1 when '30d' then 2 else 3 end,
    s.unique_canonical_jobs desc,
    s.source
