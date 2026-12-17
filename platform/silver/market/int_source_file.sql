-- Silver: unified view of all stored raw files (from _manifest.jsonl) and JobTech market
-- archives (from manifest_*.json), so gold.mart_source_file never reads bronze directly.
select
    'raw_file' as record_kind,
    source,
    source_file,
    cast(null as varchar) as archive,
    url,
    sha256,
    bytes,
    cast(null as bigint) as ad_count,
    cast(null as bigint) as ads_read,
    cast(null as bigint) as duplicates,
    fetched_at,
    content_changed_at,
    source_modified_at,
    run_id
from {{ ref('stg_raw_file') }}
union all
select
    'market_archive' as record_kind,
    'jobtech_market' as source,
    'jobtech/market/manifest_' || archive || '.json' as source_file,
    archive,
    source_url as url,
    sha256,
    cast(null as bigint) as bytes,
    cast(ads as bigint) as ad_count,
    cast(ads_read as bigint) as ads_read,
    cast(duplicates as bigint) as duplicates,
    ingested_at as fetched_at,
    cast(null as timestamptz) as content_changed_at,
    cast(null as timestamptz) as source_modified_at,
    cast(null as varchar) as run_id
from {{ ref('stg_market_manifests') }}
