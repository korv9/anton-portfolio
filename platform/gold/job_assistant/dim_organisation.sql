-- Dimension: one row per legal entity (organisation number) any employer fact names: its ads,
-- TED awards, career boards or SCB's register; JobAd Links ads count where their name ties to it.
-- Register, latest annual report and industry kind are joined on the number; absent where not fetched.
--
-- name, by precedence (name_source says which): the name its own ads use most (ties: the latest
-- ad's, then the first alphabetically), else its career board's, else the name the TED notice gives
-- the winner, else SCB's registered name. legal_name is SCB's registered name as SCB writes it. aliases: every name any source wrote for the number
-- (ads, JobAd Links ads tied to it, career boards, TED), so a search on a brand or an older name finds it.
{{ config(materialized='table') }}
with keys as (
    select organisation_number from {{ ref('fct_org_job_ads') }}
    union select organisation_number from {{ ref('fct_org_ted_awards') }}
    union select organisation_number from {{ ref('fct_org_career_board_days') }}
    union select organisation_number from {{ ref('int_org_companies') }}
),
ad_counts as (
    select organisation_number, count(*) as ads,
           count(*) filter (where is_open) as open_ads, min(published_date) as first_ad, max(published_date) as last_ad
    from {{ ref('fct_org_job_ads') }} where organisation_number is not null group by all
),
ad_names as (
    select organisation_number, employer_as_written as name
    from {{ ref('fct_org_job_ads') }}
    where organisation_number is not null and employer_as_written is not null
    group by organisation_number, employer_as_written
    qualify row_number() over (partition by organisation_number
                               order by count(*) desc, max(published_date) desc, employer_as_written) = 1
),
board_counts as (
    select organisation_number, count(distinct board) as career_boards
    from {{ ref('fct_org_career_board_days') }} where organisation_number is not null group by all
),
board_names as (
    select organisation_number, employer_as_written as name
    from {{ ref('fct_org_career_board_days') }}
    where organisation_number is not null and employer_as_written is not null
    group by organisation_number, employer_as_written
    qualify row_number() over (partition by organisation_number
                               order by count(*) desc, max(day) desc, employer_as_written) = 1
),
aliases as (
    select organisation_number, list(distinct name order by name) as aliases
    from (
        select organisation_number, employer_as_written as name from {{ ref('fct_org_job_ads') }}
        union select organisation_number, employer_as_written from {{ ref('fct_org_link_ads') }}
        union select organisation_number, employer_as_written from {{ ref('fct_org_career_board_days') }}
        union select organisation_number, winner_name from {{ ref('fct_org_ted_awards') }}
        union select organisation_number, legal_name from {{ ref('int_org_companies') }}
        union select organisation_number, trade_name from {{ ref('int_org_companies') }}
    )
    where organisation_number is not null and name is not null
    group by 1
),
link_ads as (
    select organisation_number, count(*) as link_ads, count(*) filter (where is_open and not on_platsbanken) as open_elsewhere
    from {{ ref('fct_org_link_ads') }} where organisation_number is not null group by all
),
ted_counts as (
    select organisation_number, count(*) as ted_awards, max(published_date) as last_award_published_date
    from {{ ref('fct_org_ted_awards') }} group by all
),
ted_names as (
    select organisation_number, winner_name as name
    from {{ ref('fct_org_ted_awards') }}
    where winner_name is not null
    group by organisation_number, winner_name
    qualify row_number() over (partition by organisation_number
                               order by count(*) desc, max(published_date) desc, winner_name) = 1
),
companies as (
    select * from {{ ref('int_org_companies') }}
)
select
    k.organisation_number,
    coalesce(a.name, b.name, t.name, c.legal_name) as name,
    case when a.name is not null then 'ads' when b.name is not null then 'career_board'
         when t.name is not null then 'ted' when c.legal_name is not null then 'register' end as name_source,
    c.legal_name,
    c.trade_name,
    c.domain,
    coalesce(al.aliases, []) as aliases,
    case left(k.organisation_number, 1)
        when '2' then 'public' when '5' then 'company' when '7' then 'cooperative'
        when '8' then 'nonprofit' when '9' then 'partnership' when '6' then 'partnership'
        when '3' then 'foreign' else 'other'
    end as sector,
    c.legal_form,
    c.active,
    c.registered_date,
    c.insolvency_warning,
    c.business_description,
    c.hq_city,
    c.sni_code,
    c.sni_text,
    c.section_code,
    c.section_text,
    c.report_year_end,
    c.revenue,
    c.profit,
    c.employees,
    c.kind,
    coalesce(c.intermediary, false) as intermediary,
    coalesce(ac.ads, 0) as ads,
    coalesce(ac.open_ads, 0) as open_ads,
    ac.first_ad,
    ac.last_ad,
    coalesce(l.link_ads, 0) as link_ads,
    coalesce(l.open_elsewhere, 0) as open_elsewhere,
    coalesce(bc.career_boards, 0) as career_boards,
    coalesce(tc.ted_awards, 0) as ted_awards,
    tc.last_award_published_date
from keys as k
left join ad_counts as ac using (organisation_number)
left join ad_names as a using (organisation_number)
left join board_counts as bc using (organisation_number)
left join board_names as b using (organisation_number)
left join link_ads as l using (organisation_number)
left join ted_counts as tc using (organisation_number)
left join ted_names as t using (organisation_number)
left join aliases as al using (organisation_number)
left join companies as c using (organisation_number)
where k.organisation_number is not null
