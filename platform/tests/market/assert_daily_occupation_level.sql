-- Level-mixing guard: fact_market_ad_daily must reference only level = 'field' or 'unknown'.
select d.date_day, d.occupation_field_id, o.level
from {{ ref('fact_market_ad_daily') }} as d
left join {{ ref('dim_occupation') }} as o
    on o.occupation_id = d.occupation_field_id
where o.level is null or o.level not in ('field', 'unknown')
