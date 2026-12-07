-- Gold: canonical Data/IT jobs deduplicated across Platsbanken, JobAd Links, ATS boards and JSearch.
{{ config(materialized='table') }}
select
    cast(canonical_job_id as varchar) as canonical_job_id,
    cast(organisation_number as varchar) as organisation_number,
    cast(employer as varchar) as employer,
    cast(headline as varchar) as headline,
    cast(normalized_title as varchar) as normalized_title,
    cast(municipality as varchar) as municipality,
    cast(region as varchar) as region,
    cast(published_at as varchar) as published_at,
    cast(first_seen_at as varchar) as first_seen_at,
    cast(last_seen_at as varchar) as last_seen_at,
    cast(application_deadline as varchar) as application_deadline,
    cast(closed_at as varchar) as closed_at,
    cast(current_status as varchar) as current_status,
    cast(canonical_source as varchar) as canonical_source,
    cast(source_url as varchar) as source_url,
    cast(application_url as varchar) as application_url,
    cast(source_count as bigint) as source_count,
    cast(merged_ids_json as varchar) as merged_ids_json,
    cast(data_quality_score as double) as data_quality_score,
    cast(data_it as boolean) as data_it
from {{ ref('int_canonical_jobs') }}
