-- Fact: one row per JobAd Links ad (other job boards' Data/IT ads, int_job_links_ads), with the
-- organisation number its employer name has in the ad store: a name key (job_match_key) that
-- the store's ads tie to exactly one legal number, both read before a comma ("Bolagsverket,
-- It-avdelningen" is Bolagsverket). A name with none, or with several, stays null.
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
)
select
    l.link_id,
    n.organisation_number,
    l.employer as employer_as_written,
    l.headline,
    cast(coalesce(l.published, l.first_snapshot) as date) as published_date,
    cast(l.first_snapshot as date) as first_seen_date,
    l.removed_on as removed_date,
    l.is_current as is_open,
    l.platsbanken_id is not null as on_platsbanken,
    len(l.links) as boards
from links as l
left join names as n using (name_key)
