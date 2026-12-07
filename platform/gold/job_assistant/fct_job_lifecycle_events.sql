-- Gold: append-only job lifecycle events across Platsbanken, JobAd Links, ATS boards and JSearch.
{{ config(materialized='table') }}
select
    cast(event_id as varchar) as event_id,
    cast(canonical_job_id as varchar) as canonical_job_id,
    cast(source_id as varchar) as source_id,
    cast(external_job_id as varchar) as external_job_id,
    cast(run_id as varchar) as run_id,
    cast(event_type as varchar) as event_type,
    cast(event_at as varchar) as event_at,
    cast(source_published_at as varchar) as source_published_at,
    cast(content_hash as varchar) as content_hash,
    cast(details_json as varchar) as details_json
from {{ ref('int_job_lifecycle_events') }}
