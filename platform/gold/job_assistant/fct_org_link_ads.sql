-- Fact: one row per JobAd Links ad (other job boards' Data/IT ads, int_job_links_ads), with its
-- organisation number, by precedence (organisation_source says which):
--   store_ad  the JobStream ad it links (int_job_links_dedup match platsbanken) has a legal number:
--             that ad's, whatever name Links wrote (link 01882b19… says "Saab Automobile AB" for
--             Platsbanken ad 31780736, SAAB Aktiebolag 5560360793)
--   name      else the number its employer name has in the ad store: a name key (job_match_key)
--             the store's ads tie to exactly one legal number, both read before a comma
--             ("Bolagsverket, It-avdelningen" is Bolagsverket)
-- A name with no number, or with several, stays null: an ambiguous match is left unresolved.
{{ config(materialized='table') }}
with names as (
    select {{ job_match_key("split_part(employer_as_written, ',', 1)") }} as name_key,
           min(organisation_number) as organisation_number
    from {{ ref('fct_org_job_ads') }}
    where organisation_number is not null
    group by 1
    having count(distinct organisation_number) = 1
),
links as (
    select *, {{ job_match_key("split_part(employer, ',', 1)") }} as name_key
    from {{ ref('int_job_links_ads') }}
),
store_ads as (
    select d.link_id, a.organisation_number
    from {{ ref('int_job_links_dedup') }} as d
    join {{ ref('fct_org_job_ads') }} as a on a.ad_id = d.jobstream_ad_id and a.source = 'store'
    where d.match = 'platsbanken' and a.organisation_number is not null
)
select
    l.link_id,
    coalesce(s.organisation_number, n.organisation_number) as organisation_number,
    case when s.organisation_number is not null then 'store_ad'
         when n.organisation_number is not null then 'name' end as organisation_source,
    l.employer as employer_as_written,
    l.headline,
    cast(coalesce(l.published, l.first_snapshot) as date) as published_date,
    cast(l.first_snapshot as date) as first_seen_date,
    l.removed_on as removed_date,
    l.is_current as is_open,
    l.platsbanken_id is not null as on_platsbanken,
    len(l.links) as boards
from links as l
left join store_ads as s using (link_id)
left join names as n using (name_key)
