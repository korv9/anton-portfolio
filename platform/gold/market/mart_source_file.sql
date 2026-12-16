-- Gold mart: all stored raw files and JobTech market archives (from int_source_file).
-- Replaces mart_market_archives. Market exports filter record_kind = 'market_archive'.
-- collection_coverage is added in Phase 5.
{{ config(materialized='table') }}
select
    record_kind,
    source,
    source_file,
    archive,
    url,
    sha256,
    bytes,
    ad_count,
    ads_read,
    duplicates,
    fetched_at,
    content_changed_at,
    source_modified_at,
    run_id,
    cast('{{ run_started_at }}' as timestamptz) as built_at
from {{ ref('int_source_file') }}
