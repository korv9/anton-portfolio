-- The county total over all fields in fact_market_ad_monthly keeps every ad from int_market_ads,
-- including those without an occupation field ('unknown').
with fact_totals as (
    select year(month_start_date) as year, region, sum(ad_count)::bigint as ads
    from {{ ref('fact_market_ad_monthly') }}
    group by 1, 2
),
silver_totals as (
    select year(month) as year, region, sum(ads)::bigint as ads
    from {{ ref('int_market_ads') }}
    group by 1, 2
)
select f.year, f.region, f.ads, s.ads as source_ads
from fact_totals as f
full join silver_totals as s using (year, region)
where f.ads is distinct from s.ads
