-- Level-mixing guard: fact_market_ad_monthly must point occupation_group_id to level 'group'/'unknown'
-- and occupation_field_id to level 'field'/'unknown'.
select f.month_start_date, f.occupation_group_id, f.occupation_field_id, g.level as group_level, fl.level as field_level
from {{ ref('fact_market_ad_monthly') }} as f
left join {{ ref('dim_occupation') }} as g on g.occupation_id = f.occupation_group_id
left join {{ ref('dim_occupation') }} as fl on fl.occupation_id = f.occupation_field_id
where g.level is null or g.level not in ('group', 'unknown')
   or fl.level is null or fl.level not in ('field', 'unknown')
