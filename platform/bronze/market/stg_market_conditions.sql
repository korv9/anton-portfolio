-- Ads per publication month and occupation field by conditions of employment, as each archive
-- file holds them: typed, labels unchanged, with the archive the row came from. Silver
-- (int_market_conditions) maps the labels and counts each ad once.
with src as (
    select
        cast(publication_month || '-01' as date) as month,
        field_id,
        employment_type,
        working_hours,
        experience_required,
        ads,
        vacancies,
        regexp_extract(filename, '_(\d{4}(-Q\d)?|stream)\.parquet$', 1) as archive
    from {{ source('jobtech_market', 'conditions') }}
    where publication_month similar to '\d{4}-\d{2}'
)
select
    src.*,
    cast(null as varchar) as source_file,
    try_cast(m.counted_at as timestamptz) as ingested_at
from src
left join {{ ref('stg_market_manifests') }} as m using (archive)
