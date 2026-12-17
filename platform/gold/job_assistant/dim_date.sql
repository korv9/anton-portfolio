-- Gold dimension: calendar day table spanning from the earliest observed fact date
-- to the latest observed fact date (at least 60 days ahead of today).
-- Replaces dim_calendar_day; adds month_start_date and built_at.
{{ config(materialized='table') }}
with bounds as (
    select
        least(
            coalesce((select min(published_date) from {{ ref('int_job_ad') }} where published_date is not null), current_date),
            coalesce((select min(first_seen_date) from {{ ref('int_job_ad') }} where first_seen_date is not null), current_date),
            coalesce((select min(published_date) from {{ ref('int_org_ted_awards') }} where published_date is not null), current_date),
            coalesce((select min(day) from {{ ref('int_org_career_board_days') }} where day is not null), current_date),
            current_date
        ) as first_day,
        greatest(
            coalesce((select max(published_date) from {{ ref('int_job_ad') }} where published_date is not null), current_date),
            coalesce((select max(published_date) from {{ ref('int_org_ted_awards') }} where published_date is not null), current_date),
            coalesce((select max(day) from {{ ref('int_org_career_board_days') }} where day is not null), current_date),
            cast(current_date + interval 60 day as date)
        ) as last_day
)
select
    cast(d as date) as date_day,
    cast(year(d) as integer) as year,
    cast(month(d) as integer) as month,
    cast(date_trunc('month', d) as date) as month_start_date,
    cast(strftime(d, '%Y-%m') as varchar) as year_month,
    cast(isodow(d) as integer) as iso_weekday,
    cast(strftime(d, '%G-W%V') as varchar) as iso_week,
    cast('{{ run_started_at }}' as timestamptz) as built_at
from bounds, range(first_day, cast(last_day + interval 1 day as date), interval 1 day) as t(d)
