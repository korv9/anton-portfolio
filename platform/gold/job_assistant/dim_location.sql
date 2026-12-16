-- Gold dimension: distinct (country, municipality, region) tuples observed across job ads,
-- plus an explicit 'unknown' row for ads without location attributes.
{{ config(materialized='table') }}
with observed as (
    select
        location_sk,
        nullif(trim(country), '') as country,
        nullif(trim(municipality), '') as municipality,
        nullif(trim(region), '') as region,
        max(ingested_at) as ingested_at
    from {{ ref('int_job_ad') }}
    where nullif(trim(country), '') is not null
       or nullif(trim(municipality), '') is not null
       or nullif(trim(region), '') is not null
    group by 1, 2, 3, 4
),
unknown_row as (
    select
        {{ location_sk('cast(null as varchar)', 'cast(null as varchar)', 'cast(null as varchar)') }} as location_sk,
        cast(null as varchar) as country,
        cast(null as varchar) as municipality,
        cast(null as varchar) as region,
        cast(null as timestamptz) as ingested_at
),
combined as (
    select
        location_sk,
        country,
        municipality,
        region,
        cast(null as varchar) as municipality_code,
        false as is_unknown,
        ingested_at
    from observed
    union all
    select
        location_sk,
        country,
        municipality,
        region,
        cast(null as varchar) as municipality_code,
        true as is_unknown,
        ingested_at
    from unknown_row
)
select
    cast(location_sk as varchar) as location_sk,
    cast(country as varchar) as country,
    cast(municipality as varchar) as municipality,
    cast(region as varchar) as region,
    cast(municipality_code as varchar) as municipality_code,
    cast(is_unknown as boolean) as is_unknown,
    cast(ingested_at as timestamptz) as ingested_at,
    cast('{{ run_started_at }}' as timestamptz) as built_at
from combined
