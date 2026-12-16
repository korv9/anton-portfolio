-- Silver: append-only job lifecycle events across Platsbanken, JobAd Links, ATS boards and JSearch.
-- Closing rules:
--   * Platsbanken: explicit 'removed' / 'left_field' events close immediately.
--   * ATS boards: absence on 1 successful board crawl emits 'missing_in_feed'; 2 consecutive
--     successful board crawls without the URL emits 'closed'; reappearance emits 'reopened'.
--   * JobAd Links: absence from subsequent snapshots emits 'closed'.
--   * JSearch: top-10 absence never closes on its own; only closes when its canonical job closes.
{{ config(materialized='table') }}
with pb_events as (
    select
        e.ad_id,
        e.event_number,
        e.observed_at,
        e.event,
        e.content_hash,
        lag(e.event) over (partition by e.ad_id order by e.event_number) as prev_event,
        coalesce(a.duplicate_of, e.ad_id) as canonical_job_id,
        cast(a.published as varchar) as source_published_at
    from {{ ref('stg_job_assistant_ad_events') }} as e
    left join {{ ref('int_job_assistant_ads') }} as a using (ad_id)
),
pb_mapped as (
    select
        canonical_job_id,
        'platsbanken' as source_id,
        ad_id as external_job_id,
        cast(null as varchar) as run_id,
        case
            when event = 'new' then 'discovered'
            when event in ('removed', 'left_field') then 'closed'
            when event = 'changed' and prev_event in ('removed', 'left_field') then 'reopened'
            else 'updated'
        end as event_type,
        cast(observed_at as varchar) as event_at,
        source_published_at,
        content_hash,
        json_object('raw_event', event, 'event_number', event_number)::varchar as details_json
    from pb_events
),
ats_ok_days as (
    select distinct board, day
    from {{ ref('int_org_career_board_days') }}
    where status = 'ok' and truncated is false
),
ats_positions as (
    select
        board,
        url,
        'ats-' || left(sha256(url), 16) as external_job_id,
        min(day) as first_day,
        min(cast(published as varchar)) as source_published_at
    from {{ ref('int_org_career_positions') }}
    join ats_ok_days using (board, day)
    where counts and url is not null
    group by 1, 2
),
ats_present as (
    select distinct board, url, day
    from {{ ref('int_org_career_positions') }}
    where url is not null
),
ats_grid as (
    select
        p.board,
        p.url,
        p.external_job_id,
        p.first_day,
        p.source_published_at,
        d.day,
        (pr.url is not null) as is_present
    from ats_positions as p
    join ats_ok_days as d
      on d.board = p.board and d.day >= p.first_day
    left join ats_present as pr
      on pr.board = p.board and pr.url = p.url and pr.day = d.day
),
ats_streaks as (
    select
        *,
        lag(is_present) over (partition by board, url order by day) as prev_present,
        sum(case when is_present then 1 else 0 end) over (partition by board, url order by day) as present_island
    from ats_grid
),
ats_numbered as (
    select
        *,
        case
            when not is_present then sum(case when not is_present then 1 else 0 end)
                over (partition by board, url, present_island order by day)
            else 0
        end as missed_runs
    from ats_streaks
),
ats_events as (
    select
        coalesce(r.canonical_job_id, n.external_job_id) as canonical_job_id,
        'ats' as source_id,
        n.external_job_id,
        cast(null as varchar) as run_id,
        case
            when n.day = n.first_day then 'discovered'
            when n.is_present and n.prev_present = false then 'reopened'
            when n.missed_runs = 1 then 'missing_in_feed'
            when n.missed_runs = 2 then 'closed'
        end as event_type,
        cast(n.day as varchar) as event_at,
        n.source_published_at,
        cast(null as varchar) as content_hash,
        case
            when n.missed_runs = 1 then json_object('board', n.board, 'missed_runs', 1)::varchar
            when n.missed_runs = 2 then json_object('board', n.board, 'missed_runs', 2, 'reason', 'missing_in_feed_threshold')::varchar
            else json_object('board', n.board)::varchar
        end as details_json
    from ats_numbered as n
    left join {{ ref('int_job_source_references') }} as r
      on r.source = 'ats' and r.external_job_id = n.external_job_id
    where n.day = n.first_day
       or (n.is_present and n.prev_present = false)
       or n.missed_runs in (1, 2)
),
links_base as (
    select
        coalesce(r.canonical_job_id, 'links-' || a.link_id) as canonical_job_id,
        'links-' || a.link_id as external_job_id,
        a.first_snapshot,
        a.last_snapshot,
        a.content_versions,
        a.removed_on,
        cast(a.published as varchar) as source_published_at,
        a.content_hash
    from {{ ref('int_job_links_ads') }} as a
    left join {{ ref('int_job_source_references') }} as r
      on r.source = 'job_links' and r.external_job_id = 'links-' || a.link_id
),
links_events as (
    select
        canonical_job_id, 'job_links' as source_id, external_job_id,
        cast(null as varchar) as run_id, 'discovered' as event_type,
        cast(first_snapshot as varchar) as event_at, source_published_at, content_hash,
        json_object('source', 'job_links')::varchar as details_json
    from links_base
    union all
    select
        canonical_job_id, 'job_links' as source_id, external_job_id,
        cast(null as varchar) as run_id, 'updated' as event_type,
        cast(last_snapshot as varchar) as event_at, source_published_at, content_hash,
        json_object('content_versions', content_versions)::varchar as details_json
    from links_base
    where content_versions > 1
    union all
    select
        canonical_job_id, 'job_links' as source_id, external_job_id,
        cast(null as varchar) as run_id, 'closed' as event_type,
        cast(removed_on as varchar) as event_at, source_published_at, content_hash,
        json_object('reason', 'absent_from_snapshot')::varchar as details_json
    from links_base
    where removed_on is not null
),
jsearch_base as (
    select
        coalesce(r.canonical_job_id, 'jsearch-' || j.jsearch_id) as canonical_job_id,
        coalesce(r.external_job_id, 'jsearch-' || j.jsearch_id) as external_job_id,
        j.first_seen_at,
        cast(j.posted as varchar) as source_published_at,
        c.current_status as canonical_status,
        c.closed_at as canonical_closed_at
    from {{ ref('int_jsearch_ads') }} as j
    left join {{ ref('int_job_source_references') }} as r
      on r.source = 'jsearch' and r.external_job_id = 'jsearch-' || j.jsearch_id
    left join {{ ref('int_canonical_jobs') }} as c
      on c.canonical_job_id = r.canonical_job_id
),
jsearch_events as (
    select
        canonical_job_id, 'jsearch' as source_id, external_job_id,
        cast(null as varchar) as run_id, 'discovered' as event_type,
        cast(first_seen_at as varchar) as event_at, source_published_at,
        cast(null as varchar) as content_hash,
        json_object('source', 'jsearch')::varchar as details_json
    from jsearch_base
    where first_seen_at is not null
    union all
    select
        canonical_job_id, 'jsearch' as source_id, external_job_id,
        cast(null as varchar) as run_id, 'closed' as event_type,
        canonical_closed_at as event_at, source_published_at,
        cast(null as varchar) as content_hash,
        json_object('reason', 'linked_canonical_closed')::varchar as details_json
    from jsearch_base
    where canonical_status = 'closed' and canonical_closed_at is not null
),
merged_events as (
    select
        canonical_job_id,
        source as source_id,
        external_job_id,
        cast(null as varchar) as run_id,
        'merged' as event_type,
        coalesce(first_seen_at, last_seen_at, cast(current_date as varchar)) as event_at,
        cast(null as varchar) as source_published_at,
        cast(null as varchar) as content_hash,
        json_object(
            'match_rule', match_rule,
            'match_confidence', match_confidence,
            'merged_from_id', external_job_id
        )::varchar as details_json
    from {{ ref('int_job_source_references') }}
    where match_rule <> 'canonical'
),
unioned as (
    select * from pb_mapped
    union all
    select * from ats_events
    union all
    select * from links_events
    union all
    select * from jsearch_events
    union all
    select * from merged_events
)
select
    md5(canonical_job_id || '|' || source_id || '|' || external_job_id || '|' || event_type || '|' || coalesce(event_at, '')) as event_id,
    canonical_job_id,
    source_id,
    external_job_id,
    run_id,
    event_type,
    event_at,
    source_published_at,
    content_hash,
    details_json
from unioned
where canonical_job_id is not null and event_at is not null
qualify row_number() over (partition by event_id order by event_at) = 1
