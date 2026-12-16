-- Gold dimension: canonical deduplicated jobs across Platsbanken, JobAd Links, ATS boards
-- and JSearch. Replaces mart_canonical_jobs with proper date/timestamp types and lineage columns.
{{ config(materialized='table') }}
with ad_lineage as (
    select
        canonical_job_id,
        max(row_changed_at) as row_changed_at,
        max(ingested_at) as ingested_at
    from {{ ref('int_job_ad') }}
    where canonical_job_id is not null
    group by 1
)
select
    cast(c.canonical_job_id as varchar) as canonical_job_id,
    cast({{ organisation_sk('c.organisation_number', 'c.employer') }} as varchar) as organisation_sk,
    cast(c.organisation_number as varchar) as organisation_number,
    cast(c.employer as varchar) as employer_name,
    cast(c.headline as varchar) as title,
    cast(c.normalized_title as varchar) as normalized_title,
    cast(c.municipality as varchar) as municipality,
    cast(c.region as varchar) as region,
    cast(try_cast(left(c.published_at, 10) as date) as date) as published_date,
    cast(try_cast(left(c.first_seen_at, 10) as date) as date) as first_seen_date,
    cast(case when length(c.first_seen_at) > 10 then try_cast(c.first_seen_at as timestamptz) end as timestamptz) as first_seen_at,
    cast(try_cast(left(c.last_seen_at, 10) as date) as date) as last_seen_date,
    cast(case when length(c.last_seen_at) > 10 then try_cast(c.last_seen_at as timestamp) end as timestamp) as last_seen_at,
    cast(try_cast(left(c.application_deadline, 10) as date) as date) as application_deadline_date,
    cast(case when length(c.application_deadline) > 10 then try_cast(c.application_deadline as timestamp) end as timestamp) as application_deadline_at,
    cast(try_cast(left(c.closed_at, 10) as date) as date) as closed_date,
    cast(case when length(c.closed_at) > 10 then try_cast(c.closed_at as timestamp) end as timestamp) as closed_at,
    cast(c.current_status as varchar) as current_status,
    cast(c.canonical_source as varchar) as canonical_source,
    cast(c.source_url as varchar) as source_url,
    cast(c.application_url as varchar) as application_url,
    cast(c.source_count as bigint) as source_count,
    cast(c.merged_ids_json as varchar) as merged_ids_json,
    cast(c.data_quality_score as double) as data_quality_score,
    cast(c.data_it as boolean) as is_data_it,
    cast(l.row_changed_at as timestamptz) as row_changed_at,
    cast(l.ingested_at as timestamptz) as ingested_at,
    cast('{{ run_started_at }}' as timestamptz) as built_at
from {{ ref('int_canonical_jobs') }} as c
left join ad_lineage as l using (canonical_job_id)
