-- Silver: one row per Data/IT ad and technology it names, for every board the job search watches,
-- read with the job search's one vocabulary (seed technology_patterns, the patterns
-- helpers/job_skills.py reads):
--   platsbanken   store and archive ads (int_job_ads_all, each ad once): store ads from their whole
--                 text, archive ads from the technologies history.py tagged them with (the archives'
--                 text leaves out bulleted lists, so they name fewer)
--   elsewhere     JobAd Links ads (headline, JobTech's short summary and its enrichment's competences)
--   career_board  positions on the employers' own boards (their titles only), on each day read
-- is_open: the board's rule for Platsbanken (int_job_ads_all). Only current Links ads and the
-- positions of the latest day read are kept: only what is open is compared with a stack there.
{{ config(materialized='table') }}
with ads as (
    select ad_id, source, organisation_number, published_date, is_open
    from {{ ref('int_job_ads_all') }}
),
store as (
    select a.*, s.skill
    from ads as a
    join {{ ref('int_job_assistant_ads') }} as t using (ad_id)
    cross join {{ ref('technology_patterns') }} as s
    where a.source = 'store' and regexp_matches(lower(concat_ws(' ', t.headline, t.description)), s.pattern)
),
archive as (
    select a.*, unnest(t.features) as skill
    from ads as a
    join {{ ref('stg_job_assistant_archived_ads') }} as t using (ad_id)
    where a.source = 'archive'
),
links as (
    select l.link_id as ad_id, 'elsewhere' as source, cast(null as varchar) as organisation_number,
           cast(coalesce(l.published, l.first_snapshot) as date) as published_date, l.is_current as is_open, s.skill
    from {{ ref('int_job_links_ads') }} as l
    cross join {{ ref('technology_patterns') }} as s
    where l.is_current
      and regexp_matches(lower(concat_ws(' ', l.headline, l.brief, array_to_string(l.competencies, ' '))), s.pattern)
),
latest as (
    select max(day) as day from {{ ref('int_org_career_positions') }}
),
boards as (
    select p.url as ad_id, 'career_board' as source, p.organisation_number, p.day as published_date,
           p.day = latest.day as is_open, s.skill
    from {{ ref('int_org_career_positions') }} as p, latest
    cross join {{ ref('technology_patterns') }} as s
    where p.day = latest.day and p.counts
      and regexp_matches(lower(concat_ws(' ', p.title, p.description)), s.pattern)
)
select ad_id, case when source in ('store', 'archive') then 'platsbanken' else source end as board,
       organisation_number, published_date, is_open, skill
from (select * from store union all select * from archive union all select * from links union all select * from boards)
