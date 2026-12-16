-- Gold fact: monthly job market ads and vacancies by occupation field and employment conditions.
-- Replaces mart_market_conditions_yearly and mart_market_conditions_yearly_total.
-- Cannot be merged into fact_market_ad_monthly because the source lacks occupation group and county.
{{ config(materialized='table', contract={'enforced': true}) }}
select
    cast(month as date) as month_start_date,
    cast(coalesce(field_id, 'unknown') as varchar) as occupation_field_id,
    cast(employment_type as varchar) as employment_type,
    cast(working_hours as varchar) as working_hours,
    cast(experience_required as boolean) as is_experience_required,
    sum(ads)::bigint as ad_count,
    sum(vacancies)::bigint as vacancy_count,
    cast(max(ingested_at) as timestamptz) as ingested_at,
    cast('{{ run_started_at }}' as timestamptz) as built_at
from {{ ref('int_market_conditions') }}
group by 1, 2, 3, 4, 5
