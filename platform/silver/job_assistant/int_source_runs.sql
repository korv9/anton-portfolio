-- Silver: unified append-only source run log across all Bronze sources, backfilled with
-- historical ads.py runs from stg_job_assistant_runs so cutover preserves full 7-day history.
{{ config(materialized='table') }}
with structured as (
    select
        run_id,
        source_id,
        partition_key,
        cast(timezone('UTC', started_at) as date) as run_day,
        started_at,
        finished_at,
        outcome,
        records_fetched,
        records_new,
        records_updated,
        records_closed,
        records_unchanged,
        cursor_before,
        cursor_after,
        http_status,
        error_code,
        error_message
    from {{ ref('stg_source_runs') }}
    where run_id is not null and started_at is not null
),
legacy_ads as (
    select
        md5('jobtech_jobstream|' || cast(started as varchar)) as run_id,
        'jobtech_jobstream' as source_id,
        'default' as partition_key,
        cast(timezone('UTC', started) as date) as run_day,
        started as started_at,
        finished as finished_at,
        case when outcome = 'ok' then 'succeeded' else 'failed' end as outcome,
        coalesce(ads_new, 0) + coalesce(ads_changed, 0) + coalesce(ads_removed, 0) as records_fetched,
        coalesce(ads_new, 0) as records_new,
        coalesce(ads_changed, 0) as records_updated,
        coalesce(ads_removed, 0) as records_closed,
        0 as records_unchanged,
        cast(null as varchar) as cursor_before,
        cast(null as varchar) as cursor_after,
        cast(null as integer) as http_status,
        case when outcome = 'ok' then null else split_part(outcome, ':', 1) end as error_code,
        case when outcome = 'ok' then null else outcome end as error_message
    from {{ ref('stg_job_assistant_runs') }}
    where started is not null
      and started not in (
          select started_at from structured where source_id = 'jobtech_jobstream'
      )
)
select * from structured
union all
select * from legacy_ads
