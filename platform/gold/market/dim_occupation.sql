-- Gold dimension: JobTech occupation taxonomy tree (levels: 'field', 'group', plus 'unknown').
-- Replaces dim_market_field and dim_market_occupation_group. Level 'occupation' is added in Phase 5.
-- Always filter explicitly on `level` when joining from facts to prevent mixing taxonomy levels.
{{ config(materialized='table', contract={'enforced': true}) }}
with fields as (
    select
        cast(field_id as varchar) as occupation_id,
        cast('field' as varchar) as level,
        cast(arg_max(field, month) as varchar) as occupation_name,
        cast(null as varchar) as parent_occupation_id,
        cast(null as varchar) as ssyk,
        cast(count(distinct group_id) as bigint) as occupation_group_count,
        cast(min(month) as date) as first_month_date,
        cast(max(month) as date) as last_month_date,
        cast(max(ingested_at) as timestamptz) as ingested_at
    from {{ ref('int_market_ads') }}
    where field_id is not null
    group by field_id
),
groups as (
    select
        cast(group_id as varchar) as occupation_id,
        cast('group' as varchar) as level,
        cast(arg_max(occupation_group, month) as varchar) as occupation_name,
        cast(arg_max(field_id, month) as varchar) as parent_occupation_id,
        cast(arg_max(ssyk, month) as varchar) as ssyk,
        cast(null as bigint) as occupation_group_count,
        cast(min(month) as date) as first_month_date,
        cast(max(month) as date) as last_month_date,
        cast(max(ingested_at) as timestamptz) as ingested_at
    from {{ ref('int_market_ads') }}
    where group_id is not null
    group by group_id
),
unknown_row as (
    select
        cast('unknown' as varchar) as occupation_id,
        cast('unknown' as varchar) as level,
        cast('Okänt yrke' as varchar) as occupation_name,
        cast(null as varchar) as parent_occupation_id,
        cast(null as varchar) as ssyk,
        cast(null as bigint) as occupation_group_count,
        cast(null as date) as first_month_date,
        cast(null as date) as last_month_date,
        cast(null as timestamptz) as ingested_at
),
unioned as (
    select * from fields
    union all
    select * from groups
    union all
    select * from unknown_row
)
select
    occupation_id,
    level,
    occupation_name,
    parent_occupation_id,
    ssyk,
    occupation_group_count,
    first_month_date,
    last_month_date,
    ingested_at,
    cast('{{ run_started_at }}' as timestamptz) as built_at
from unioned
