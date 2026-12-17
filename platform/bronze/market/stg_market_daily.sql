-- Ads and vacancies per publication day and occupation field from JobTech's stream.
select
    d.*,
    cast(null as varchar) as source_file,
    (select max(try_cast(counted_at as timestamptz)) from {{ ref('stg_market_manifests') }} where archive = 'stream') as ingested_at
from {{ source('jobtech_market', 'daily') }} as d
