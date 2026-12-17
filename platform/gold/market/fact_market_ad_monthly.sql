-- Gold fact: monthly job market ads and vacancies at finest available grain
-- (month_start_date, occupation_group_id, occupation_field_id, region, archive).
-- Replaces mart_market_field_monthly, mart_market_field_monthly_total,
-- mart_market_occupation_yearly, mart_market_region_yearly, mart_market_region_yearly_total,
-- and mart_market_period / int_market_periods (via is_ytd_comparable).
-- Ads without an occupation group or field map to 'unknown' so sums equal the whole market.
{{ config(materialized='table', contract={'enforced': true}) }}
with bounds as (
    select max(month)::date as last_complete_month
    from {{ ref('int_market_ads') }}
    where month < date_trunc('month', current_date)
),
base as (
    select
        cast(a.month as date) as month_start_date,
        cast(coalesce(a.group_id, 'unknown') as varchar) as occupation_group_id,
        cast(coalesce(a.field_id, 'unknown') as varchar) as occupation_field_id,
        cast(a.region as varchar) as region,
        cast(a.archive as varchar) as archive,
        sum(a.ads)::bigint as ad_count,
        sum(a.vacancies)::bigint as vacancy_count,
        (a.archive = 'stream') as is_preliminary,
        max(a.ingested_at) as ingested_at
    from {{ ref('int_market_ads') }} as a
    group by 1, 2, 3, 4, 5, 8
)
select
    b.month_start_date,
    b.occupation_group_id,
    b.occupation_field_id,
    b.region,
    b.archive,
    b.ad_count,
    b.vacancy_count,
    b.is_preliminary,
    cast(
        b.month_start_date < date_trunc('month', current_date)
        and month(b.month_start_date) <= month(bounds.last_complete_month)
        as boolean
    ) as is_ytd_comparable,
    cast(b.ingested_at as timestamptz) as ingested_at,
    cast('{{ run_started_at }}' as timestamptz) as built_at
from base as b
cross join bounds
