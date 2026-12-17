-- Gold dimension: one row per employer observed across ads, TED awards, career boards and
-- SCB's register, plus an explicit 'unknown' row.
-- Legal entities (organisation_number is not null) are keyed by md5('org:' || organisation_number).
-- Employers without an organisation number are keyed by md5('name:' || job_match_key(name)).
-- Descriptive attributes only; all counts live in mart_organisation_current.
{{ config(materialized='table') }}
with legal_keys as (
    select organisation_number from {{ ref('int_job_ad') }} where source = 'platsbanken' and not is_duplicate and organisation_number is not null
    union select organisation_number from {{ ref('int_org_ted_awards') }} where organisation_number is not null
    union select organisation_number from {{ ref('int_org_career_board_days') }} where organisation_number is not null
    union select organisation_number from {{ ref('int_org_companies') }} where organisation_number is not null
),
ad_names as (
    select organisation_number, employer_as_written as name
    from {{ ref('int_job_ad') }}
    where source = 'platsbanken' and not is_duplicate and organisation_number is not null and employer_as_written is not null
    group by organisation_number, employer_as_written
    qualify row_number() over (partition by organisation_number
                               order by count(*) desc, max(published_date) desc, employer_as_written) = 1
),
board_names as (
    select organisation_number, employer_as_written as name
    from {{ ref('int_org_career_board_days') }}
    where organisation_number is not null and employer_as_written is not null
    group by organisation_number, employer_as_written
    qualify row_number() over (partition by organisation_number
                               order by count(*) desc, max(day) desc, employer_as_written) = 1
),
ted_names as (
    select organisation_number, winner_name as name
    from {{ ref('int_org_ted_awards') }}
    where organisation_number is not null and winner_name is not null
    group by organisation_number, winner_name
    qualify row_number() over (partition by organisation_number
                               order by count(*) desc, max(published_date) desc, winner_name) = 1
),
aliases as (
    select organisation_number, list(distinct name order by name) as aliases
    from (
        select organisation_number, employer_as_written as name from {{ ref('int_job_ad') }} where source = 'platsbanken' and not is_duplicate
        union select organisation_number, employer_as_written from {{ ref('int_job_ad') }} where source = 'job_links'
        union select organisation_number, employer_as_written from {{ ref('int_org_career_board_days') }}
        union select organisation_number, winner_name from {{ ref('int_org_ted_awards') }}
        union select organisation_number, legal_name from {{ ref('int_org_companies') }}
        union select organisation_number, trade_name from {{ ref('int_org_companies') }}
    )
    where organisation_number is not null and name is not null
    group by 1
),
org_lineage as (
    select organisation_number, max(ingested_at) as ingested_at
    from {{ ref('int_job_ad') }}
    where organisation_number is not null
    group by 1
),
companies as (
    select * from {{ ref('int_org_companies') }}
),
legal_orgs as (
    select
        {{ organisation_sk('k.organisation_number', 'cast(null as varchar)') }} as organisation_sk,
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
        c.active as is_active,
        c.registered_date,
        c.insolvency_warning as has_insolvency_warning,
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
        coalesce(c.intermediary, false) as is_intermediary,
        false as is_unknown,
        ol.ingested_at
    from legal_keys as k
    left join ad_names as a using (organisation_number)
    left join board_names as b using (organisation_number)
    left join ted_names as t using (organisation_number)
    left join aliases as al using (organisation_number)
    left join companies as c using (organisation_number)
    left join org_lineage as ol using (organisation_number)
),
name_only_sources as (
    select
        organisation_sk,
        employer_as_written as name,
        published_date,
        ingested_at
    from {{ ref('int_job_ad') }}
    where organisation_number is null
      and nullif({{ job_match_key('employer_as_written') }}, '') is not null
    union all
    select
        {{ organisation_sk('organisation_number', 'employer') }} as organisation_sk,
        employer as name,
        try_cast(left(published_at, 10) as date) as published_date,
        cast(null as timestamptz) as ingested_at
    from {{ ref('int_canonical_jobs') }}
    where organisation_number is null
      and nullif({{ job_match_key('employer') }}, '') is not null
),
name_only_orgs as (
    select
        organisation_sk,
        cast(null as varchar) as organisation_number,
        arg_max(name, published_date) as name,
        'ads' as name_source,
        cast(null as varchar) as legal_name,
        cast(null as varchar) as trade_name,
        cast(null as varchar) as domain,
        list(distinct name order by name) filter (where name is not null) as aliases,
        'unknown' as sector,
        cast(null as varchar) as legal_form,
        cast(null as boolean) as is_active,
        cast(null as date) as registered_date,
        cast(null as boolean) as has_insolvency_warning,
        cast(null as varchar) as business_description,
        cast(null as varchar) as hq_city,
        cast(null as varchar) as sni_code,
        cast(null as varchar) as sni_text,
        cast(null as varchar) as section_code,
        cast(null as varchar) as section_text,
        cast(null as date) as report_year_end,
        cast(null as double) as revenue,
        cast(null as double) as profit,
        cast(null as double) as employees,
        cast(null as varchar) as kind,
        false as is_intermediary,
        false as is_unknown,
        max(ingested_at) as ingested_at
    from name_only_sources
    group by 1
),
unknown_row as (
    select
        {{ organisation_sk('cast(null as varchar)', 'cast(null as varchar)') }} as organisation_sk,
        cast(null as varchar) as organisation_number,
        cast(null as varchar) as name,
        cast(null as varchar) as name_source,
        cast(null as varchar) as legal_name,
        cast(null as varchar) as trade_name,
        cast(null as varchar) as domain,
        cast([] as varchar[]) as aliases,
        'unknown' as sector,
        cast(null as varchar) as legal_form,
        cast(null as boolean) as is_active,
        cast(null as date) as registered_date,
        cast(null as boolean) as has_insolvency_warning,
        cast(null as varchar) as business_description,
        cast(null as varchar) as hq_city,
        cast(null as varchar) as sni_code,
        cast(null as varchar) as sni_text,
        cast(null as varchar) as section_code,
        cast(null as varchar) as section_text,
        cast(null as date) as report_year_end,
        cast(null as double) as revenue,
        cast(null as double) as profit,
        cast(null as double) as employees,
        cast(null as varchar) as kind,
        false as is_intermediary,
        true as is_unknown,
        cast(null as timestamptz) as ingested_at
),
combined as (
    select * from legal_orgs
    union all
    select * from name_only_orgs
    union all
    select * from unknown_row
)
select
    cast(organisation_sk as varchar) as organisation_sk,
    cast(organisation_number as varchar) as organisation_number,
    cast(name as varchar) as name,
    cast(name_source as varchar) as name_source,
    cast(legal_name as varchar) as legal_name,
    cast(trade_name as varchar) as trade_name,
    cast(domain as varchar) as domain,
    cast(coalesce(aliases, []) as varchar[]) as aliases,
    cast(sector as varchar) as sector,
    cast(legal_form as varchar) as legal_form,
    cast(is_active as boolean) as is_active,
    cast(registered_date as date) as registered_date,
    cast(has_insolvency_warning as boolean) as has_insolvency_warning,
    cast(business_description as varchar) as business_description,
    cast(hq_city as varchar) as hq_city,
    cast(sni_code as varchar) as sni_code,
    cast(sni_text as varchar) as sni_text,
    cast(section_code as varchar) as section_code,
    cast(section_text as varchar) as section_text,
    cast(report_year_end as date) as report_year_end,
    cast(revenue as double) as revenue,
    cast(profit as double) as profit,
    cast(employees as double) as employees,
    cast(kind as varchar) as kind,
    cast(is_intermediary as boolean) as is_intermediary,
    cast(is_unknown as boolean) as is_unknown,
    cast(ingested_at as timestamptz) as ingested_at,
    cast('{{ run_started_at }}' as timestamptz) as built_at
from combined
