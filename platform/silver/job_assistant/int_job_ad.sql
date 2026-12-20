-- Silver: unified job advertisement table across all watched sources:
--   platsbanken (source_origin = 'store' and 'archive')
--   job_links   (source_origin = 'store')
--   ats         (source_origin = 'store', one row per unique URL with first/last seen dates)
--   jsearch     (source_origin = 'store')
-- Duplicate Platsbanken store rows (duplicate_of is not null) are retained with is_duplicate = true
-- so downstream consumers can either keep them (ads.json) or filter WHERE NOT is_duplicate.
-- Canonical job linkage (canonical_job_id, match_rule, match_confidence) is unpacked from
-- int_canonical_jobs.sources_json; older ads outside the canonical window remain null.
{{ config(materialized='table') }}

with pb_row_changes as (
    select
        a.ad_id,
        max(cast(e.at as timestamptz)) as row_changed_at
    from {{ ref('int_job_assistant_ads') }} as a,
         unnest(from_json(a.history, '[{"at": "VARCHAR", "event": "VARCHAR"}]')) as t(e)
    where e.event in ('new', 'changed')
    group by 1
),
pb_store as (
    select
        'platsbanken' as source,
        'store' as source_origin,
        a.ad_id as external_job_id,
        a.ad_id as raw_external_id,
        {{ organisation_number('a.organisation_number') }} as organisation_number,
        case when {{ organisation_number('a.organisation_number') }} is not null then 'ad' end as organisation_source,
        cast(null as varchar[]) as board_organisation_numbers,
        a.employer as employer_as_written,
        cast(null as varchar) as board,
        a.headline as title,
        a.description,
        cast(null as varchar) as brief,
        a.text_origin,
        cast(a.contact_redactions as integer) as contact_redactions,
        cast(null as varchar[]) as competencies,
        cast(null as varchar[]) as archive_features,
        cast(null as varchar) as experience,
        a.occupation,
        a.employment_type,
        a.working_hours,
        a.workplace_model,
        a.country_code as country,
        a.municipality,
        a.region,
        cast(null as varchar) as location_raw,
        a.source_url,
        a.application_url,
        cast(null as varchar) as links_json,
        a.duplicate_of,
        a.content_hash,
        cast(coalesce(a.published, cast(a.first_seen as timestamp)) as date) as published_date,
        a.published as published_at,
        cast(a.first_seen as date) as first_seen_date,
        a.first_seen as first_seen_at,
        cast(coalesce(a.changed, cast(a.first_seen as timestamp)) as date) as last_seen_date,
        cast(a.removed_at as date) as removed_date,
        a.removed_at,
        cast(a.application_deadline as date) as application_deadline_date,
        a.application_deadline as application_deadline_at,
        a.is_open,
        a.expired as is_expired,
        (a.duplicate_of is not null) as is_duplicate,
        true as is_data_it,
        true as is_on_platsbanken,
        false as is_links_only,
        true as is_in_sweden_active,
        a.changed as source_updated_at,
        rc.row_changed_at,
        a.source_file,
        a.ingested_at
    from {{ ref('int_job_assistant_ads') }} as a
    left join pb_row_changes as rc using (ad_id)
),
pb_archive as (
    select
        'platsbanken' as source,
        'archive' as source_origin,
        a.ad_id as external_job_id,
        a.ad_id as raw_external_id,
        {{ organisation_number('a.organisation_number_raw') }} as organisation_number,
        case when {{ organisation_number('a.organisation_number_raw') }} is not null then 'ad' end as organisation_source,
        cast(null as varchar[]) as board_organisation_numbers,
        a.employer as employer_as_written,
        cast(null as varchar) as board,
        a.headline as title,
        cast(null as varchar) as description,
        cast(null as varchar) as brief,
        cast(null as varchar) as text_origin,
        cast(null as integer) as contact_redactions,
        cast(null as varchar[]) as competencies,
        a.features as archive_features,
        cast(null as varchar) as experience,
        cast(null as varchar) as occupation,
        cast(null as varchar) as employment_type,
        cast(null as varchar) as working_hours,
        a.workplace_model,
        cast(null as varchar) as country,
        a.municipality,
        a.region,
        cast(null as varchar) as location_raw,
        cast(null as varchar) as source_url,
        cast(null as varchar) as application_url,
        cast(null as varchar) as links_json,
        cast(null as varchar) as duplicate_of,
        cast(null as varchar) as content_hash,
        cast(a.published as date) as published_date,
        a.published as published_at,
        cast(null as date) as first_seen_date,
        cast(null as timestamptz) as first_seen_at,
        cast(a.published as date) as last_seen_date,
        cast(null as date) as removed_date,
        cast(null as timestamp) as removed_at,
        cast(null as date) as application_deadline_date,
        cast(null as timestamp) as application_deadline_at,
        false as is_open,
        false as is_expired,
        false as is_duplicate,
        true as is_data_it,
        true as is_on_platsbanken,
        false as is_links_only,
        true as is_in_sweden_active,
        cast(null as timestamp) as source_updated_at,
        cast(null as timestamptz) as row_changed_at,
        a.source_file,
        a.ingested_at
    from {{ ref('stg_job_assistant_archived_ads') }} as a
    where a.ad_id not in (select ad_id from {{ ref('int_job_assistant_ads') }})
      and a.published is not null
    qualify row_number() over (partition by coalesce(a.duplicate_key, a.ad_id) order by length(a.ad_id), a.ad_id) = 1
),
pb_unique_names as (
    select
        {{ job_match_key("split_part(employer_as_written, ',', 1)") }} as name_key,
        min(organisation_number) as organisation_number
    from (
        select employer_as_written, organisation_number from pb_store where not is_duplicate
        union all
        select employer_as_written, organisation_number from pb_archive
    )
    where organisation_number is not null
    group by 1
    having count(distinct organisation_number) = 1
),
links_store_match as (
    select
        d.link_id,
        a.organisation_number
    from {{ ref('int_job_links_dedup') }} as d
    join pb_store as a
      on a.external_job_id = d.jobstream_ad_id
     and not a.is_duplicate
    where d.match = 'platsbanken'
      and a.organisation_number is not null
),
job_links as (
    select
        'job_links' as source,
        'store' as source_origin,
        {{ safe_external_id("'links-'", 'l.link_id') }} as external_job_id,
        l.link_id as raw_external_id,
        coalesce(sm.organisation_number, nm.organisation_number) as organisation_number,
        case
            when sm.organisation_number is not null then 'store_ad'
            when nm.organisation_number is not null then 'name'
        end as organisation_source,
        cast(null as varchar[]) as board_organisation_numbers,
        l.employer as employer_as_written,
        cast(null as varchar) as board,
        l.headline as title,
        cast(null as varchar) as description,
        l.brief,
        cast(null as varchar) as text_origin,
        cast(null as integer) as contact_redactions,
        l.competencies,
        cast(null as varchar[]) as archive_features,
        l.experience,
        cast(null as varchar) as occupation,
        l.employment_type,
        cast(null as varchar) as working_hours,
        cast(null as varchar) as workplace_model,
        l.country,
        l.municipality,
        l.region,
        cast(null as varchar) as location_raw,
        case when len(l.links) > 0 then l.links[1].url end as source_url,
        case when len(l.links) > 0 then l.links[1].url end as application_url,
        cast(to_json(l.links) as varchar) as links_json,
        cast(null as varchar) as duplicate_of,
        l.content_hash,
        cast(coalesce(l.published, l.first_snapshot) as date) as published_date,
        cast(l.published as timestamp) as published_at,
        cast(l.first_snapshot as date) as first_seen_date,
        cast(null as timestamptz) as first_seen_at,
        cast(l.last_snapshot as date) as last_seen_date,
        cast(l.removed_on as date) as removed_date,
        cast(null as timestamp) as removed_at,
        cast(coalesce(l.application_deadline, l.valid_through) as date) as application_deadline_date,
        cast(null as timestamp) as application_deadline_at,
        l.is_current as is_open,
        false as is_expired,
        false as is_duplicate,
        true as is_data_it,
        (l.platsbanken_id is not null) as is_on_platsbanken,
        (l.is_current and coalesce(d.match, '') = 'links_only') as is_links_only,
        true as is_in_sweden_active,
        cast(null as timestamp) as source_updated_at,
        cast(null as timestamptz) as row_changed_at,
        l.source_file,
        l.ingested_at
    from {{ ref('int_job_links_ads') }} as l
    left join {{ ref('int_job_links_dedup') }} as d using (link_id)
    left join links_store_match as sm using (link_id)
    left join pb_unique_names as nm
      on nm.name_key = {{ job_match_key("split_part(l.employer, ',', 1)") }}
),
ats_latest_day as (
    select max(day) as max_day from {{ ref('int_org_career_positions') }}
),
ats_spans as (
    select
        url,
        min(day) as first_seen_date,
        max(day) as last_seen_date,
        list(distinct organisation_number order by organisation_number)
            filter (where organisation_number is not null and counts) as open_it_orgs
    from {{ ref('int_org_career_positions') }}
    where url is not null
    group by 1
),
ats_latest_orgs as (
    select
        p.url,
        list(p.organisation_number order by p.organisation_number)
            filter (where p.organisation_number is not null and p.counts) as latest_it_orgs
    from {{ ref('int_org_career_positions') }} as p, ats_latest_day
    where p.url is not null and p.day = ats_latest_day.max_day
    group by 1
),
ats_dedup as (
    select
        p.*,
        s.first_seen_date,
        s.last_seen_date,
        (s.last_seen_date = ld.max_day) as is_open,
        lo.latest_it_orgs
    from {{ ref('int_org_career_positions') }} as p
    join ats_spans as s using (url)
    cross join ats_latest_day as ld
    left join ats_latest_orgs as lo using (url)
    where p.url is not null
    qualify row_number() over (
        partition by p.url
        order by p.day desc, p.organisation_number desc nulls last, p.data_it desc, p.board desc
    ) = 1
),
ats as (
    select
        'ats' as source,
        'store' as source_origin,
        'ats-' || left(sha256(url), 16) as external_job_id,
        url as raw_external_id,
        organisation_number,
        case when organisation_number is not null then 'career_board' end as organisation_source,
        latest_it_orgs as board_organisation_numbers,
        board as employer_as_written,
        board,
        title,
        description,
        cast(null as varchar) as brief,
        text_origin,
        cast(contact_redactions as integer) as contact_redactions,
        cast(null as varchar[]) as competencies,
        cast(null as varchar[]) as archive_features,
        cast(null as varchar) as experience,
        cast(null as varchar) as occupation,
        employment_type,
        cast(null as varchar) as working_hours,
        workplace_model,
        country,
        cast(null as varchar) as municipality,
        cast(null as varchar) as region,
        location as location_raw,
        url as source_url,
        url as application_url,
        cast(null as varchar) as links_json,
        cast(null as varchar) as duplicate_of,
        cast(null as varchar) as content_hash,
        case when published <= current_date + interval 1 day then published else null end as published_date,
        cast(case when published <= current_date + interval 1 day then published else null end as timestamp) as published_at,
        first_seen_date,
        cast(null as timestamptz) as first_seen_at,
        last_seen_date,
        cast(null as date) as removed_date,
        cast(null as timestamp) as removed_at,
        application_deadline as application_deadline_date,
        cast(null as timestamp) as application_deadline_at,
        is_open,
        false as is_expired,
        false as is_duplicate,
        coalesce(counts, false) as is_data_it,
        false as is_on_platsbanken,
        false as is_links_only,
        coalesce(in_sweden_active, true) as is_in_sweden_active,
        cast(null as timestamp) as source_updated_at,
        cast(null as timestamptz) as row_changed_at,
        source_file,
        ingested_at
    from ats_dedup
),
jsearch as (
    select
        'jsearch' as source,
        'store' as source_origin,
        {{ safe_external_id("'jsearch-'", 'jsearch_id') }} as external_job_id,
        jsearch_id as raw_external_id,
        organisation_number,
        case when organisation_number is not null then 'ad' end as organisation_source,
        cast(null as varchar[]) as board_organisation_numbers,
        employer as employer_as_written,
        cast(null as varchar) as board,
        title,
        cast(null as varchar) as description,
        brief,
        cast(null as varchar) as text_origin,
        cast(null as integer) as contact_redactions,
        cast(null as varchar[]) as competencies,
        cast(null as varchar[]) as archive_features,
        cast(null as varchar) as experience,
        cast(null as varchar) as occupation,
        cast(null as varchar) as employment_type,
        cast(null as varchar) as working_hours,
        cast(null as varchar) as workplace_model,
        country,
        city as municipality,
        cast(null as varchar) as region,
        city as location_raw,
        cast(coalesce(publisher_url, json_extract_string(links, '$[0]')) as varchar) as source_url,
        cast(json_extract_string(links, '$[0]') as varchar) as application_url,
        cast(links as varchar) as links_json,
        cast(null as varchar) as duplicate_of,
        cast(null as varchar) as content_hash,
        cast(posted as date) as published_date,
        cast(posted as timestamp) as published_at,
        cast(first_seen_at as date) as first_seen_date,
        cast(first_seen_at as timestamptz) as first_seen_at,
        cast(last_seen_at as date) as last_seen_date,
        cast(closed_at as date) as removed_date,
        cast(null as timestamp) as removed_at,
        cast(null as date) as application_deadline_date,
        cast(null as timestamp) as application_deadline_at,
        is_current as is_open,
        false as is_expired,
        false as is_duplicate,
        true as is_data_it,
        false as is_on_platsbanken,
        false as is_links_only,
        true as is_in_sweden_active,
        cast(null as timestamp) as source_updated_at,
        cast(null as timestamptz) as row_changed_at,
        source_file,
        ingested_at
    from {{ ref('int_jsearch_ads') }}
),
unioned as (
    select * from pb_store
    union all
    select * from pb_archive
    union all
    select * from job_links
    union all
    select * from ats
    union all
    select * from jsearch
),
canonical_refs as (
    select
        c.canonical_job_id,
        c.municipality as canonical_municipality,
        c.region as canonical_region,
        json_extract_string(s.item, '$.source') as source,
        json_extract_string(s.item, '$.source_id') as external_job_id,
        coalesce(json_extract_string(s.item, '$.match_evidence'), 'canonical') as match_rule,
        coalesce(try_cast(json_extract(s.item, '$.match_confidence') as double), 1.0) as match_confidence
    from {{ ref('int_canonical_jobs') }} as c,
         unnest(from_json(c.sources_json, '["JSON"]')) as s(item)
    where json_extract_string(s.item, '$.source') is not null
      and json_extract_string(s.item, '$.source_id') is not null
    qualify row_number() over (
        partition by json_extract_string(s.item, '$.source'), json_extract_string(s.item, '$.source_id')
        order by coalesce(try_cast(json_extract(s.item, '$.match_confidence') as double), 1.0) desc, c.canonical_job_id
    ) = 1
),
resolved as (
    select
        u.*,
        r.canonical_job_id,
        r.match_rule,
        r.match_confidence,
        case
            when u.source = 'jsearch' then coalesce(nullif(trim(r.canonical_municipality), ''), nullif(trim(u.municipality), ''))
            else coalesce(nullif(trim(u.municipality), ''), nullif(trim(r.canonical_municipality), ''))
        end as norm_municipality,
        coalesce(nullif(trim(u.region), ''), nullif(trim(r.canonical_region), '')) as norm_region
    from unioned as u
    left join canonical_refs as r
      on r.source = u.source
     and r.external_job_id = u.external_job_id
)
select
    {{ job_ad_sk('source', 'external_job_id') }} as job_ad_sk,
    source,
    source_origin,
    external_job_id,
    raw_external_id,
    canonical_job_id,
    match_rule,
    match_confidence,
    {{ organisation_sk('organisation_number', 'employer_as_written') }} as organisation_sk,
    organisation_number,
    organisation_source,
    board_organisation_numbers,
    {{ location_sk('country', 'norm_municipality', 'norm_region') }} as location_sk,
    employer_as_written,
    board,
    title,
    description,
    brief,
    text_origin,
    contact_redactions,
    competencies,
    archive_features,
    experience,
    occupation,
    employment_type,
    working_hours,
    workplace_model,
    country,
    norm_municipality as municipality,
    norm_region as region,
    location_raw,
    source_url,
    application_url,
    links_json,
    duplicate_of,
    content_hash,
    published_date,
    published_at,
    first_seen_date,
    first_seen_at,
    last_seen_date,
    removed_date,
    removed_at,
    application_deadline_date,
    application_deadline_at,
    is_open,
    is_expired,
    is_duplicate,
    is_data_it,
    is_on_platsbanken,
    is_links_only,
    is_in_sweden_active,
    source_updated_at,
    row_changed_at,
    source_file,
    ingested_at
from resolved
