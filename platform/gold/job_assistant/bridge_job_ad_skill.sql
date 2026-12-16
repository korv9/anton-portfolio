-- Gold bridge: one row per (job_ad_sk, skill) detected across Platsbanken (store + archive),
-- JobAd Links (current), and employer ATS career boards (open Data/IT), using the shared
-- technology_patterns seed vocabulary.
-- Replaces silver.int_ad_skills; adds match_method to record how each skill was matched.
{{ config(materialized='table') }}
with store_skills as (
    select
        a.job_ad_sk,
        a.source,
        a.external_job_id,
        a.raw_external_id,
        a.organisation_number,
        a.published_date,
        a.is_open,
        s.skill,
        'regex_text' as match_method,
        a.ingested_at
    from {{ ref('int_job_ad') }} as a
    cross join {{ ref('technology_patterns') }} as s
    where a.source = 'platsbanken'
      and a.source_origin = 'store'
      and not a.is_duplicate
      and regexp_matches(lower(concat_ws(' ', a.title, a.description)), s.pattern)
),
archive_skills as (
    select
        a.job_ad_sk,
        a.source,
        a.external_job_id,
        a.raw_external_id,
        a.organisation_number,
        a.published_date,
        a.is_open,
        t.skill,
        'archive_tag' as match_method,
        a.ingested_at
    from {{ ref('int_job_ad') }} as a,
         unnest(coalesce(a.archive_features, [])) as t(skill)
    where a.source = 'platsbanken'
      and a.source_origin = 'archive'
      and t.skill is not null
),
links_skills as (
    select
        a.job_ad_sk,
        a.source,
        a.external_job_id,
        a.raw_external_id,
        a.organisation_number,
        a.published_date,
        a.is_open,
        s.skill,
        'regex_text_and_competencies' as match_method,
        a.ingested_at
    from {{ ref('int_job_ad') }} as a
    cross join {{ ref('technology_patterns') }} as s
    where a.source = 'job_links'
      and a.is_open
      and regexp_matches(
          lower(concat_ws(' ', a.title, a.brief, array_to_string(coalesce(a.competencies, []), ' '))),
          s.pattern
      )
),
ats_skills as (
    select
        a.job_ad_sk,
        a.source,
        a.external_job_id,
        a.raw_external_id,
        a.organisation_number,
        coalesce(a.last_seen_date, a.published_date) as published_date,
        a.is_open,
        s.skill,
        'regex_text' as match_method,
        a.ingested_at
    from {{ ref('int_job_ad') }} as a
    cross join {{ ref('technology_patterns') }} as s
    where a.source = 'ats'
      and a.is_open
      and a.is_data_it
      and regexp_matches(lower(concat_ws(' ', a.title, a.description)), s.pattern)
),
unioned as (
    select * from store_skills
    union all
    select * from archive_skills
    union all
    select * from links_skills
    union all
    select * from ats_skills
)
select
    cast(job_ad_sk as varchar) as job_ad_sk,
    cast(source as varchar) as source,
    cast(external_job_id as varchar) as external_job_id,
    cast(raw_external_id as varchar) as raw_external_id,
    cast(organisation_number as varchar) as organisation_number,
    cast(published_date as date) as published_date,
    cast(is_open as boolean) as is_open,
    cast(skill as varchar) as skill,
    cast(match_method as varchar) as match_method,
    cast(ingested_at as timestamptz) as ingested_at,
    cast('{{ run_started_at }}' as timestamptz) as built_at
from unioned
qualify row_number() over (partition by job_ad_sk, skill order by match_method) = 1
