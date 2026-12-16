-- Ads and vacancies per publication month, occupation group and county as each archive file
-- holds them: typed, with the archive the row came from. The rules that make one count out of
-- overlapping archives are silver's (int_market_ads).
with src as (
    select
        cast(publication_month || '-01' as date) as month,
        field_id,
        field,
        group_id,
        ssyk,
        occupation_group,
        region,
        ads,
        vacancies,
        regexp_extract(filename, '_(\d{4}(-Q\d)?|stream)\.parquet$', 1) as archive
    from {{ source('jobtech_market', 'ads') }}
    where publication_month similar to '\d{4}-\d{2}'
)
select
    src.*,
    cast(null as varchar) as source_file,
    try_cast(m.counted_at as timestamptz) as ingested_at
from src
left join {{ ref('stg_market_manifests') }} as m using (archive)
