-- Silver: one row per Swedish JSearch job across all stored daily snapshots, with first/last
-- seen dates, active status and unambiguous legal organisation number tie when available.
{{ config(materialized='table') }}
with snapshots as (
    select
        snapshot_date,
        jsearch_id,
        employer,
        {{ organisation_number('organisation_number_raw') }} as parsed_org,
        title,
        city,
        country,
        remote,
        posted,
        retrieved_at,
        publisher,
        publisher_url,
        brief,
        apply_options,
        links,
        source_file,
        ingested_at
    from {{ ref('stg_jsearch_ads') }}
    where upper(coalesce(country, '')) = 'SE'
      and jsearch_id is not null
),
days as (
    select distinct snapshot_date from snapshots
),
spans as (
    select
        jsearch_id,
        min(snapshot_date) as first_seen_at,
        max(snapshot_date) as last_seen_at,
        count(*) as snapshots_seen
    from snapshots
    group by jsearch_id
),
latest as (
    select * exclude (snapshot_date)
    from snapshots
    qualify row_number() over (partition by jsearch_id order by snapshot_date desc, retrieved_at desc nulls last) = 1
),
store_names as (
    select
        {{ job_match_key('employer') }} as emp_key,
        min(organisation_number) as organisation_number
    from {{ ref('int_job_assistant_ads') }}
    where organisation_number is not null
      and {{ job_match_key('employer') }} <> ''
    group by 1
    having count(distinct organisation_number) = 1
)
select
    latest.jsearch_id,
    latest.employer,
    coalesce(latest.parsed_org, store_names.organisation_number) as organisation_number,
    latest.title,
    latest.city,
    latest.country,
    latest.remote,
    latest.posted,
    latest.retrieved_at,
    latest.publisher,
    latest.publisher_url,
    latest.brief,
    latest.apply_options,
    latest.links,
    latest.source_file,
    latest.ingested_at,
    spans.first_seen_at,
    spans.last_seen_at,
    spans.snapshots_seen,
    (select min(days.snapshot_date) from days where days.snapshot_date > spans.last_seen_at) as closed_at,
    spans.last_seen_at = (select max(snapshot_date) from days) as is_current
from spans
join latest using (jsearch_id)
left join store_names on {{ job_match_key('latest.employer') }} = store_names.emp_key
