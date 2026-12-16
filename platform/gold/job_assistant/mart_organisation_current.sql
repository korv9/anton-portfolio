-- Mart: one row per legal entity in dim_organisation (organisation_number is not null) with
-- current and historical counts per watched source and observation dates.
-- Contains only keys, counts, and observation dates; join dim_organisation for descriptive fields.
{{ config(materialized='table') }}
with ad_counts as (
    select
        organisation_number,
        count(*)::bigint as ad_count,
        count(*) filter (where is_open)::bigint as open_ad_count,
        min(published_date) as first_ad_date,
        max(published_date) as last_ad_date
    from {{ ref('fact_job_ad') }}
    where source = 'platsbanken' and not is_duplicate and organisation_number is not null
    group by 1
),
link_counts as (
    select
        organisation_number,
        count(*)::bigint as link_ad_count,
        count(*) filter (where is_open and not is_on_platsbanken)::bigint as open_elsewhere_count
    from {{ ref('fact_job_ad') }}
    where source = 'job_links' and organisation_number is not null
    group by 1
),
links_day as (
    select max(first_seen_date) as day from {{ ref('fact_job_ad') }} where source = 'job_links'
),
board_counts as (
    select
        organisation_number,
        count(distinct board)::bigint as career_board_count
    from {{ ref('fact_career_board_daily') }}
    where organisation_number is not null
    group by 1
),
latest_board_day as (
    select max(date_day) as day from {{ ref('fact_career_board_daily') }}
),
answered as (
    select distinct b.organisation_number
    from {{ ref('fact_career_board_daily') }} as b, latest_board_day
    where b.date_day = latest_board_day.day and b.status = 'ok' and b.organisation_number is not null
),
positions as (
    select u.organisation_number, count(*)::bigint as open_positions
    from {{ ref('fact_job_ad') }} as p,
         unnest(coalesce(p.board_organisation_numbers, [])) as u(organisation_number)
    where p.source = 'ats' and p.is_open and p.is_data_it
    group by 1
),
ted_counts as (
    select
        organisation_number,
        count(*)::bigint as ted_award_count,
        max(published_date) as last_award_published_date
    from {{ ref('fact_ted_award') }}
    where organisation_number is not null
    group by 1
)
select
    cast(o.organisation_sk as varchar) as organisation_sk,
    cast(o.organisation_number as varchar) as organisation_number,
    cast(coalesce(ac.ad_count, 0) as bigint) as ad_count,
    cast(coalesce(ac.open_ad_count, 0) as bigint) as open_ad_count,
    cast(ac.first_ad_date as date) as first_ad_date,
    cast(ac.last_ad_date as date) as last_ad_date,
    cast(coalesce(lc.link_ad_count, 0) as bigint) as link_ad_count,
    cast(coalesce(lc.open_elsewhere_count, 0) as bigint) as open_elsewhere_count,
    cast((select day from links_day) as date) as links_day,
    cast(coalesce(bc.career_board_count, 0) as bigint) as career_board_count,
    cast(case when a.organisation_number is not null then coalesce(p.open_positions, 0) end as bigint) as career_board_open_count,
    cast((select day from latest_board_day) as date) as career_board_day,
    cast(coalesce(tc.ted_award_count, 0) as bigint) as ted_award_count,
    cast(tc.last_award_published_date as date) as last_award_published_date,
    cast('{{ run_started_at }}' as timestamptz) as built_at
from {{ ref('dim_organisation') }} as o
left join ad_counts as ac using (organisation_number)
left join link_counts as lc using (organisation_number)
left join board_counts as bc using (organisation_number)
left join answered as a using (organisation_number)
left join positions as p using (organisation_number)
left join ted_counts as tc using (organisation_number)
where o.organisation_number is not null
