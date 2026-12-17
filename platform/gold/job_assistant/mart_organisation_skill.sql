-- Mart: one row per organisation and technology, from its own ads on every watched board
-- (bridge_job_ad_skill joined with fact_job_ad):
--   asked              its Platsbanken ads in the window that named it (store and archives)
--   last_asked         the latest of them
--   open_platsbanken   its open Platsbanken ads that name it now (the board's open rule)
--   open_elsewhere     its current JobAd Links ads, not on Platsbanken, that name it
--   open_career_board  open Data/IT positions on its own career boards whose titles name it
-- organisations.py publishes it, so Upcoming roles compares a stack with open ads per source.
{{ config(materialized='table') }}
with non_ats as (
    select
        a.organisation_number as org,
        s.job_ad_sk,
        s.source,
        s.published_date,
        s.is_open,
        a.is_on_platsbanken,
        s.skill
    from {{ ref('bridge_job_ad_skill') }} as s
    join {{ ref('fact_job_ad') }} as a using (job_ad_sk)
    where s.source in ('platsbanken', 'job_links')
      and a.organisation_number is not null
),
ats as (
    select
        u.organisation_number as org,
        s.job_ad_sk,
        s.source,
        s.published_date,
        s.is_open,
        false as is_on_platsbanken,
        s.skill
    from {{ ref('bridge_job_ad_skill') }} as s
    join {{ ref('fact_job_ad') }} as a using (job_ad_sk),
         unnest(coalesce(a.board_organisation_numbers, [])) as u(organisation_number)
    where s.source = 'ats'
),
ads as (
    select * from non_ats
    union all
    select * from ats
)
select
    org as organisation_number,
    skill,
    count(distinct job_ad_sk) filter (where source = 'platsbanken') as asked,
    max(published_date) filter (where source = 'platsbanken') as last_asked,
    count(distinct job_ad_sk) filter (where source = 'platsbanken' and is_open) as open_platsbanken,
    count(distinct job_ad_sk) filter (where source = 'job_links' and is_open and not is_on_platsbanken) as open_elsewhere,
    count(distinct job_ad_sk) filter (where source = 'ats' and is_open) as open_career_board
from ads
where org is not null and org in (select organisation_number from {{ ref('dim_organisation') }})
group by 1, 2
