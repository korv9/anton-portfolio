-- Mart: one row per legal entity (dim_organisation) with what is open now in each watched source,
-- each with the day it was last observed, so zero observed is told apart from not covered:
--   open_ads               open Data/IT ads in the JobStream store (Platsbanken)
--   open_elsewhere         current JobAd Links ads not on Platsbanken, where the name ties to the number
--   career_board_open      Data/IT positions in Sweden (or with no place) open on its own career boards
--                          on career_board_day; null when none of its boards answered that day
-- signals.py and organisations.py read this, so the counts mean the same in both files.
{{ config(materialized='table') }}
with latest as (
    select max(day) as day from {{ ref('fct_org_career_board_days') }}
),
answered as (
    select distinct b.organisation_number
    from {{ ref('fct_org_career_board_days') }} as b, latest
    where b.day = latest.day and b.status = 'ok' and b.organisation_number is not null
),
positions as (
    select p.organisation_number, count(*) filter (where p.counts) as open_positions
    from {{ ref('fct_org_career_positions') }} as p, latest
    where p.day = latest.day and p.organisation_number is not null
    group by 1
),
links_day as (
    select max(first_seen_date) as day from {{ ref('fct_org_link_ads') }}
)
select
    o.organisation_number,
    o.name,
    o.name_source,
    o.legal_name,
    o.aliases,
    o.sector,
    o.intermediary,
    o.registered_date,
    o.insolvency_warning,
    o.business_description,
    o.hq_city,
    o.open_ads,
    o.last_ad,
    o.open_elsewhere,
    (select day from links_day) as links_day,
    o.career_boards,
    case when a.organisation_number is not null then coalesce(p.open_positions, 0) end as career_board_open,
    (select day from latest) as career_board_day,
    o.ted_awards,
    o.last_award_published_date
from {{ ref('dim_organisation') }} as o
left join answered as a using (organisation_number)
left join positions as p using (organisation_number)
