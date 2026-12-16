-- Ads and vacancies per month, occupation group and county, from every archive since 2020,
-- each ad counted once (macros/market.sql). A few ads carry a publication date outside their
-- archive's period (a handful in the year before, some far in the future); only months from
-- 2020 up to the current month count. The county is the ad's workplace county; ads with none,
-- or "Ospecificerad arbetsort", are kept as an unknown county so national totals stay whole.
-- Stream months are preliminary and are replaced when their archive is published.
with source as (
    select * replace (
        case when region is null or region in ('', 'Ospecificerad arbetsort') then 'Okänt län'
             else region end as region)
    from {{ ref('stg_market_ads') }}
)
select
    month, field_id, field, group_id, ssyk, occupation_group, region, archive,
    sum(ads)::bigint as ads,
    sum(vacancies)::bigint as vacancies,
    max(ingested_at) as ingested_at
from source
where month between date '2020-01-01' and date_trunc('month', current_date)
  and {{ market_in_own_period('source') }}
group by 1, 2, 3, 4, 5, 6, 7, 8
