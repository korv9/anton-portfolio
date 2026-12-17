-- Gold fact: append-only job lifecycle events across Platsbanken, JobAd Links, ATS boards
-- and JSearch. Unpacks Platsbanken history directly from int_job_assistant_ads (replacing
-- stg_job_assistant_ad_events, int_job_lifecycle_events, and fct_job_lifecycle_events).
{{ config(materialized='table') }}
with runs_by_day as (
    select
        source_id,
        run_day,
        arg_max(run_id, started_at) as run_id
    from {{ ref('int_source_runs') }}
    where run_id is not null and run_day is not null
    group by 1, 2
),
pb_runs as (
    select
        run_id,
        started_at,
        coalesce(finished_at, started_at + interval '1 hour') as ended_at
    from {{ ref('int_source_runs') }}
    where source_id = 'jobtech_jobstream' and run_id is not null and started_at is not null
),
pb_raw_events as (
    select
        a.ad_id,
        cast(row_number() over (partition by a.ad_id order by t.e.at) as integer) as event_number,
        cast(t.e.at as timestamptz) as observed_at,
        t.e.event as event,
        t.e.hash as content_hash,
        a.duplicate_of,
        a.published
    from {{ ref('int_job_assistant_ads') }} as a,
         unnest(from_json(a.history, '[{"at": "VARCHAR", "event": "VARCHAR", "hash": "VARCHAR"}]')) as t(e)
),
pb_events as (
    select
        e.ad_id,
        e.event_number,
        e.observed_at,
        e.event,
        e.content_hash,
        lag(e.event) over (partition by e.ad_id order by e.event_number) as prev_event,
        coalesce(e.duplicate_of, e.ad_id) as canonical_job_id,
        cast(e.published as date) as source_published_date,
        (
            select r.run_id
            from pb_runs as r
            where e.observed_at >= r.started_at - interval '5 seconds'
              and e.observed_at <= r.ended_at + interval '5 seconds'
            order by r.started_at desc
            limit 1
        ) as run_id
    from pb_raw_events as e
),
pb_mapped as (
    select
        canonical_job_id,
        'platsbanken' as source,
        ad_id as external_job_id,
        run_id,
        case
            when event = 'new' then 'discovered'
            when event in ('removed', 'left_field') then 'closed'
            when event = 'changed' and prev_event in ('removed', 'left_field') then 'reopened'
            else 'updated'
        end as event_type,
        cast(timezone('UTC', observed_at) as date) as event_date,
        observed_at as event_at,
        cast(observed_at as varchar) as event_key_ts,
        source_published_date,
        content_hash,
        json_object('raw_event', event, 'event_number', event_number)::varchar as details_json,
        observed_at as ingested_at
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
        min(cast(published as date)) as source_published_date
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
        p.source_published_date,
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
ats_with_prev as (
    select
        *,
        lag(missed_runs) over (partition by board, url order by day) as prev_missed_runs
    from ats_numbered
),
ats_events as (
    select
        coalesce(r.canonical_job_id, n.external_job_id) as canonical_job_id,
        'ats' as source,
        n.external_job_id,
        rd.run_id,
        case
            when n.day = n.first_day then 'discovered'
            when n.is_present and coalesce(n.prev_missed_runs, 0) >= 2 then 'reopened'
            when n.missed_runs = 1 then 'missing_in_feed'
            when n.missed_runs = 2 then 'closed'
        end as event_type,
        n.day as event_date,
        cast(null as timestamptz) as event_at,
        cast(n.day as varchar) as event_key_ts,
        n.source_published_date,
        cast(null as varchar) as content_hash,
        case
            when n.missed_runs = 1 then json_object('board', n.board, 'missed_runs', 1)::varchar
            when n.missed_runs = 2 then json_object('board', n.board, 'missed_runs', 2, 'reason', 'missing_in_feed_threshold')::varchar
            else json_object('board', n.board)::varchar
        end as details_json,
        cast(null as timestamptz) as ingested_at
    from ats_with_prev as n
    left join {{ ref('int_job_ad') }} as r
      on r.source = 'ats' and r.external_job_id = n.external_job_id and r.canonical_job_id is not null
    left join runs_by_day as rd
      on rd.source_id = 'ats_boards' and rd.run_day = n.day
    where n.day = n.first_day
       or (n.is_present and coalesce(n.prev_missed_runs, 0) >= 2)
       or n.missed_runs in (1, 2)
),
links_base as (
    select
        coalesce(r.canonical_job_id, {{ safe_external_id("'links-'", 'a.link_id') }}) as canonical_job_id,
        {{ safe_external_id("'links-'", 'a.link_id') }} as external_job_id,
        a.first_snapshot,
        a.last_snapshot,
        a.content_versions,
        a.removed_on,
        cast(a.published as date) as source_published_date,
        a.content_hash,
        a.ingested_at
    from {{ ref('int_job_links_ads') }} as a
    left join {{ ref('int_job_ad') }} as r
      on r.source = 'job_links'
     and r.external_job_id = {{ safe_external_id("'links-'", 'a.link_id') }}
     and r.canonical_job_id is not null
),
links_events as (
    select
        b.canonical_job_id, 'job_links' as source, b.external_job_id,
        rd.run_id, 'discovered' as event_type,
        b.first_snapshot as event_date, cast(null as timestamptz) as event_at,
        cast(b.first_snapshot as varchar) as event_key_ts,
        b.source_published_date, b.content_hash,
        json_object('source', 'job_links')::varchar as details_json,
        b.ingested_at
    from links_base as b
    left join runs_by_day as rd on rd.source_id = 'jobtech_links' and rd.run_day = b.first_snapshot
    union all
    select
        b.canonical_job_id, 'job_links' as source, b.external_job_id,
        rd.run_id, 'updated' as event_type,
        b.last_snapshot as event_date, cast(null as timestamptz) as event_at,
        cast(b.last_snapshot as varchar) as event_key_ts,
        b.source_published_date, b.content_hash,
        json_object('content_versions', b.content_versions)::varchar as details_json,
        b.ingested_at
    from links_base as b
    left join runs_by_day as rd on rd.source_id = 'jobtech_links' and rd.run_day = b.last_snapshot
    where b.content_versions > 1
    union all
    select
        b.canonical_job_id, 'job_links' as source, b.external_job_id,
        rd.run_id, 'closed' as event_type,
        b.removed_on as event_date, cast(null as timestamptz) as event_at,
        cast(b.removed_on as varchar) as event_key_ts,
        b.source_published_date, b.content_hash,
        json_object('reason', 'absent_from_snapshot')::varchar as details_json,
        b.ingested_at
    from links_base as b
    left join runs_by_day as rd on rd.source_id = 'jobtech_links' and rd.run_day = b.removed_on
    where b.removed_on is not null
),
jsearch_base as (
    select
        coalesce(r.canonical_job_id, {{ safe_external_id("'jsearch-'", 'j.jsearch_id') }}) as canonical_job_id,
        coalesce(r.external_job_id, {{ safe_external_id("'jsearch-'", 'j.jsearch_id') }}) as external_job_id,
        j.first_seen_at,
        cast(j.posted as date) as source_published_date,
        c.current_status as canonical_status,
        try_cast(left(c.closed_at, 10) as date) as canonical_closed_date,
        try_cast(c.closed_at as timestamptz) as canonical_closed_at,
        c.closed_at as canonical_closed_raw,
        j.ingested_at
    from {{ ref('int_jsearch_ads') }} as j
    left join {{ ref('int_job_ad') }} as r
      on r.source = 'jsearch'
     and r.external_job_id = {{ safe_external_id("'jsearch-'", 'j.jsearch_id') }}
     and r.canonical_job_id is not null
    left join {{ ref('int_canonical_jobs') }} as c
      on c.canonical_job_id = r.canonical_job_id
),
jsearch_events as (
    select
        b.canonical_job_id, 'jsearch' as source, b.external_job_id,
        rd.run_id, 'discovered' as event_type,
        cast(b.first_seen_at as date) as event_date,
        cast(null as timestamptz) as event_at,
        cast(b.first_seen_at as varchar) as event_key_ts,
        b.source_published_date,
        cast(null as varchar) as content_hash,
        json_object('source', 'jsearch')::varchar as details_json,
        b.ingested_at
    from jsearch_base as b
    left join runs_by_day as rd
      on rd.source_id = 'jsearch' and rd.run_day = cast(b.first_seen_at as date)
    where b.first_seen_at is not null
    union all
    select
        canonical_job_id, 'jsearch' as source, external_job_id,
        cast(null as varchar) as run_id, 'closed' as event_type,
        canonical_closed_date as event_date,
        canonical_closed_at as event_at,
        canonical_closed_raw as event_key_ts,
        source_published_date,
        cast(null as varchar) as content_hash,
        json_object('reason', 'linked_canonical_closed')::varchar as details_json,
        ingested_at
    from jsearch_base
    where canonical_status = 'closed' and canonical_closed_date is not null
),
merged_events as (
    select
        canonical_job_id,
        source,
        external_job_id,
        cast(null as varchar) as run_id,
        'merged' as event_type,
        coalesce(first_seen_date, last_seen_date, current_date) as event_date,
        first_seen_at as event_at,
        coalesce(cast(first_seen_at as varchar), cast(first_seen_date as varchar), cast(last_seen_date as varchar), cast(current_date as varchar)) as event_key_ts,
        published_date as source_published_date,
        cast(null as varchar) as content_hash,
        json_object(
            'match_rule', match_rule,
            'match_confidence', match_confidence,
            'merged_from_id', external_job_id
        )::varchar as details_json,
        ingested_at
    from {{ ref('int_job_ad') }}
    where canonical_job_id is not null
      and match_rule is not null
      and match_rule <> 'canonical'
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
),
keyed as (
    select
        {{ surrogate_key(['canonical_job_id', 'source', 'external_job_id', 'event_type', 'event_key_ts']) }} as event_sk,
        canonical_job_id,
        source,
        external_job_id,
        run_id,
        event_type,
        event_date,
        event_at,
        source_published_date,
        content_hash,
        details_json,
        ingested_at
    from unioned
    where canonical_job_id is not null and event_date is not null
)
select
    cast(event_sk as varchar) as event_sk,
    cast(canonical_job_id as varchar) as canonical_job_id,
    cast(source as varchar) as source,
    cast(external_job_id as varchar) as external_job_id,
    cast(run_id as varchar) as run_id,
    cast(event_type as varchar) as event_type,
    cast(event_date as date) as event_date,
    cast(event_at as timestamptz) as event_at,
    cast(source_published_date as date) as source_published_date,
    cast(content_hash as varchar) as content_hash,
    cast(details_json as varchar) as details_json,
    cast(ingested_at as timestamptz) as ingested_at,
    cast('{{ run_started_at }}' as timestamptz) as built_at
from keyed
qualify row_number() over (partition by event_sk order by event_date, event_at nulls last) = 1
