-- Gold: cross-source reference bridge tying every source listing to its canonical_job_id.
{{ config(materialized='table') }}
select
    cast(canonical_job_id as varchar) as canonical_job_id,
    cast(source as varchar) as source,
    cast(external_job_id as varchar) as external_job_id,
    cast(source_url as varchar) as source_url,
    cast(application_url as varchar) as application_url,
    cast(match_rule as varchar) as match_rule,
    cast(match_confidence as double) as match_confidence,
    cast(first_seen_at as varchar) as first_seen_at,
    cast(last_seen_at as varchar) as last_seen_at,
    cast(is_active as boolean) as is_active
from {{ ref('int_job_source_references') }}
