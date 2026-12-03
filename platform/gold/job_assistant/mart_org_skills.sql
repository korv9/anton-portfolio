-- Mart: one row per organisation and technology, from its own ads on every watched board
-- (int_ad_skills; JobAd Links ads take fct_org_link_ads' organisation number):
--   asked              its Platsbanken ads in the window that named it (store and archives)
--   last_asked         the latest of them
--   open_platsbanken   its open Platsbanken ads that name it now (the board's open rule)
--   open_elsewhere     its current JobAd Links ads, not on Platsbanken, that name it
--   open_career_board  open Data/IT positions on its own career boards whose titles name it
-- organisations.py publishes it, so Upcoming roles compares a stack with open ads per source.
{{ config(materialized='table') }}
with ads as (
    select s.*, coalesce(s.organisation_number, l.organisation_number) as org,
           coalesce(l.on_platsbanken, false) as link_on_platsbanken
    from {{ ref('int_ad_skills') }} as s
    left join {{ ref('fct_org_link_ads') }} as l on s.board = 'elsewhere' and l.link_id = s.ad_id
)
select
    org as organisation_number,
    skill,
    count(distinct ad_id) filter (where board = 'platsbanken') as asked,
    max(published_date) filter (where board = 'platsbanken') as last_asked,
    count(distinct ad_id) filter (where board = 'platsbanken' and is_open) as open_platsbanken,
    count(distinct ad_id) filter (where board = 'elsewhere' and is_open and not link_on_platsbanken) as open_elsewhere,
    count(distinct ad_id) filter (where board = 'career_board' and is_open) as open_career_board
from ads
where org is not null and org in (select organisation_number from {{ ref('dim_organisation') }})
group by 1, 2
