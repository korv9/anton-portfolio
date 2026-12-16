-- Gold mart: days from publication to removal of removed Data/IT Platsbanken store ads
-- (removed in the last 30 days, first copies only), per occupation and outcome.
-- Replaces mart_job_assistant_time_to_close; renames ads -> ad_count.
{{ config(materialized='table') }}
with removed as (
    select
        occupation,
        date_diff('day', published_at::date, removed_at::date) as days_open,
        case
            when application_deadline_at is null then 'no_deadline'
            when removed_at < application_deadline_at then 'before_deadline'
            else 'to_deadline'
        end as outcome
    from {{ ref('fact_job_ad') }}
    where source = 'platsbanken'
      and source_origin = 'store'
      and not is_duplicate
      and removed_at is not null
      and removed_at >= now() - interval 30 days
      and published_at is not null
      and occupation is not null
      and removed_at::date >= published_at::date
), grouped as (
    select
        coalesce(occupation, 'all') as occupation,
        coalesce(outcome, 'all') as outcome,
        count(*)::bigint as ad_count,
        median(days_open)::double as median_days_open
    from removed
    group by grouping sets ((occupation, outcome), (occupation), (outcome), ())
)
select
    cast(occupation as varchar) as occupation,
    cast(outcome as varchar) as outcome,
    cast(ad_count as bigint) as ad_count,
    cast(case when ad_count >= {{ var('time_to_close_min_ads', 20) }} then median_days_open end as double) as median_days_open,
    cast('{{ run_started_at }}' as timestamptz) as built_at
from grouped
