-- Summing all rows (known fields + 'unknown') per day in fact_market_ad_daily equals
-- the whole-market 'all' row in stg_market_daily.
with daily_sums as (
    select date_day, sum(ad_count)::bigint as ads, sum(vacancy_count)::bigint as vacancies
    from {{ ref('fact_market_ad_daily') }}
    group by 1
),
stream_all as (
    select cast(publication_date as date) as date_day, ads::bigint as ads, vacancies::bigint as vacancies
    from {{ ref('stg_market_daily') }}
    where field_id = 'all'
)
select d.date_day, d.ads, a.ads as stream_ads, d.vacancies, a.vacancies as stream_vacancies
from daily_sums as d
full join stream_all as a using (date_day)
where d.ads is distinct from a.ads or d.vacancies is distinct from a.vacancies
