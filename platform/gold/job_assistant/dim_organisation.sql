-- Dimension: one row per legal entity (organisation number) any employer fact names: its ads,
-- TED awards, career boards or SCB's register; JobAd Links ads count where their name ties to it. The name is the one its own ads use most, else its
-- career board's, else TED's. Register, latest annual report and industry kind are joined on the
-- number; absent where not fetched.
{{ config(materialized='table') }}
with keys as (
    select organisation_number from {{ ref('fct_org_job_ads') }}
    union select organisation_number from {{ ref('fct_org_ted_awards') }}
    union select organisation_number from {{ ref('fct_org_career_board_days') }}
    union select {{ organisation_number('organisation_number_raw') }} from {{ ref('stg_company_register') }}
),
ad_names as (
    select organisation_number, mode(employer_as_written) as name, count(*) as ads,
           count(*) filter (where is_open) as open_ads, min(published_date) as first_ad, max(published_date) as last_ad
    from {{ ref('fct_org_job_ads') }} where organisation_number is not null group by all
),
board_names as (
    select organisation_number, mode(employer_as_written) as name, count(distinct board) as career_boards
    from {{ ref('fct_org_career_board_days') }} where organisation_number is not null group by all
),
link_ads as (
    select organisation_number, count(*) as link_ads, count(*) filter (where is_open and not on_platsbanken) as open_elsewhere
    from {{ ref('fct_org_link_ads') }} where organisation_number is not null group by all
),
ted as (
    select organisation_number, mode(winner_name) as name, count(*) as ted_awards, max(award_date) as last_award
    from {{ ref('fct_org_ted_awards') }} group by all
),
register as (
    select {{ organisation_number('organisation_number_raw') }} as organisation_number, *
    from {{ ref('stg_company_register') }}
),
report as (
    select {{ organisation_number('organisation_number_raw') }} as organisation_number, year_end, revenue, profit, employees
    from {{ ref('stg_company_annual_reports') }}
    qualify row_number() over (partition by organisation_number_raw order by year_end desc) = 1
),
kind as (
    select {{ organisation_number('organisation_number_raw') }} as organisation_number, kind, kind_published
    from {{ ref('stg_company_industry') }}
)
select
    k.organisation_number,
    coalesce(a.name, b.name, t.name) as name,
    case left(k.organisation_number, 1)
        when '2' then 'public' when '5' then 'company' when '7' then 'cooperative'
        when '8' then 'nonprofit' when '9' then 'partnership' when '6' then 'partnership'
        when '3' then 'foreign' else 'other'
    end as sector,
    r.legal_form,
    r.active,
    r.sni_code,
    r.sni_text,
    r.section_code,
    r.section_text,
    p.year_end as report_year_end,
    p.revenue,
    p.profit,
    p.employees,
    case when i.kind_published then i.kind end as kind,
    coalesce(i.kind_published and i.kind = 'intermediary', false) as intermediary,
    coalesce(a.ads, 0) as ads,
    coalesce(a.open_ads, 0) as open_ads,
    a.first_ad,
    a.last_ad,
    coalesce(l.link_ads, 0) as link_ads,
    coalesce(l.open_elsewhere, 0) as open_elsewhere,
    coalesce(b.career_boards, 0) as career_boards,
    coalesce(t.ted_awards, 0) as ted_awards,
    t.last_award
from keys as k
left join ad_names as a using (organisation_number)
left join board_names as b using (organisation_number)
left join link_ads as l using (organisation_number)
left join ted as t using (organisation_number)
left join register as r using (organisation_number)
left join report as p using (organisation_number)
left join kind as i using (organisation_number)
where k.organisation_number is not null
