-- Gold fact: daily new ads and vacancies per occupation field from JobTech's stream.
-- Replaces mart_market_daily and mart_market_weekly (weekly rollups are computed in export_market.py).
-- Ads without a known field are stored under occupation_field_id = 'unknown' so summing all rows
-- for a day equals the whole market total.
{{ config(materialized='table', contract={'enforced': true}) }}
select
    cast(date_day as date) as date_day,
    cast(occupation_field_id as varchar) as occupation_field_id,
    cast(ad_count as bigint) as ad_count,
    cast(vacancy_count as bigint) as vacancy_count,
    cast(ingested_at as timestamptz) as ingested_at,
    cast('{{ run_started_at }}' as timestamptz) as built_at
from {{ ref('int_market_daily') }}
