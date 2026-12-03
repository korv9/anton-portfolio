-- Dimension: one row per day from the earliest fact to 60 days ahead (the forecast horizon).
{{ config(materialized='table') }}
with bounds as (
    select least(
        (select min(published_date) from {{ ref('fct_org_job_ads') }}),
        (select min(published_date) from {{ ref('fct_org_ted_awards') }}),
        (select min(day) from {{ ref('fct_org_career_board_days') }}),
        current_date
    ) as first_day
)
select
    cast(d as date) as date_day,
    year(d) as year,
    month(d) as month,
    strftime(d, '%Y-%m') as year_month,
    isodow(d) as iso_weekday,
    strftime(d, '%G-W%V') as iso_week
from bounds, range(first_day, current_date + interval 61 day, interval 1 day) as t(d)
