-- Occupation fields (yrkesområden), with their latest label.
{{ config(materialized='table') }}
select
    field_id,
    arg_max(field, month) as field,
    count(distinct group_id) as occupation_groups
from {{ ref('int_market_ads') }}
where field_id is not null
group by field_id
