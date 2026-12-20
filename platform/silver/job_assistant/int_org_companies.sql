-- Silver: the company facts fetched per organisation number, one row each: SCB's register (legal
-- form, active, main SNI code and section), Bolagsverket's API (founding date, insolvency warning,
-- business description, HQ city), the latest digital annual report (turnover, result, employees)
-- and the employer kind industry.py published. Absent where not fetched.
with register as (
    select {{ organisation_number('organisation_number_raw') }} as organisation_number,
           legal_name, trade_name, legal_form, active, sni_code, sni_text, section_code, section_text
    from {{ ref('stg_company_register') }}
    where {{ organisation_number('organisation_number_raw') }} is not null
    qualify row_number() over (partition by {{ organisation_number('organisation_number_raw') }} order by organisation_number_raw) = 1
),
api as (
    select {{ organisation_number('organisation_number_raw') }} as organisation_number,
           legal_name, registered_date, legal_form, active, insolvency_warning,
           deregistered_reason, business_description, hq_city, sni_code, sni_text
    from {{ ref('stg_company_api') }}
    where {{ organisation_number('organisation_number_raw') }} is not null
    qualify row_number() over (partition by {{ organisation_number('organisation_number_raw') }} order by organisation_number_raw) = 1
),
report as (
    select {{ organisation_number('organisation_number_raw') }} as organisation_number,
           year_end as report_year_end, revenue, profit, employees
    from {{ ref('stg_company_annual_reports') }}
    where {{ organisation_number('organisation_number_raw') }} is not null
    qualify row_number() over (partition by {{ organisation_number('organisation_number_raw') }} order by year_end desc, organisation_number_raw) = 1
),
kind as (
    select {{ organisation_number('organisation_number_raw') }} as organisation_number,
           case when kind_published then kind end as kind,
           coalesce(kind_published and kind = 'intermediary', false) as intermediary
    from {{ ref('stg_company_industry') }}
    where {{ organisation_number('organisation_number_raw') }} is not null
    qualify row_number() over (partition by {{ organisation_number('organisation_number_raw') }} order by organisation_number_raw) = 1
),
blocked_hosts as (
    select lower(trim(host)) as host
    from {{ ref('non_company_hosts') }}
    where host is not null and trim(host) <> ''
),
unique_register_names as (
    select
        {{ job_match_key('name') }} as match_key,
        min(organisation_number) as organisation_number
    from (
        select organisation_number, legal_name as name from register where legal_name is not null
        union all
        select organisation_number, trade_name as name from register where trade_name is not null
    )
    where {{ job_match_key('name') }} <> ''
    group by 1
    having count(distinct organisation_number) = 1
),
link_domains_by_ad as (
    select
        {{ organisation_number('a.organisation_number') }} as organisation_number,
        lower(regexp_replace(
            regexp_extract(
                case when l.employer_url like 'http://%' or l.employer_url like 'https://%'
                     then l.employer_url else 'https://' || l.employer_url end,
                '^https?://([^/?#:]+)', 1
            ),
            '^www\.', ''
        )) as domain,
        2 as priority
    from {{ ref('int_job_links_ads') }} as l
    join {{ ref('stg_job_assistant_ads') }} as a on a.ad_id = l.platsbanken_id
    where l.employer_url is not null and trim(l.employer_url) <> ''
      and {{ organisation_number('a.organisation_number') }} is not null
),
link_domains_by_name as (
    select
        r.organisation_number,
        lower(regexp_replace(
            regexp_extract(
                case when l.employer_url like 'http://%' or l.employer_url like 'https://%'
                     then l.employer_url else 'https://' || l.employer_url end,
                '^https?://([^/?#:]+)', 1
            ),
            '^www\.', ''
        )) as domain,
        2 as priority
    from {{ ref('int_job_links_ads') }} as l
    join unique_register_names as r on r.match_key = {{ job_match_key('l.employer') }}
    where l.employer_url is not null and trim(l.employer_url) <> ''
),
domain_candidates as (
    select
        {{ organisation_number('organisation_number_raw') }} as organisation_number,
        lower(regexp_replace(split_part(board, '/', 2), '^www\.', '')) as domain,
        1 as priority
    from {{ ref('stg_ats_boards') }}
    where board like 'teamtailor_custom/%'
    union all
    select
        {{ organisation_number('organisation_number_raw') }} as organisation_number,
        lower(regexp_replace(
            regexp_extract(
                replace(replace(substr(board, length('jsonld_career_page/') + 1), '%3A', ':'), '%2F', '/'),
                '^https?://([^/?#:]+)', 1
            ),
            '^www\.', ''
        )) as domain,
        1 as priority
    from {{ ref('stg_ats_boards') }}
    where board like 'jsonld_career_page/%'
    union all
    select organisation_number, domain, priority from link_domains_by_ad
    union all
    select organisation_number, domain, priority from link_domains_by_name
    union all
    select
        {{ organisation_number('organisation_number') }} as organisation_number,
        lower(regexp_replace(regexp_extract(application_url, '^https?://([^/?#:]+)', 1), '^www\.', '')) as domain,
        3 as priority
    from {{ ref('stg_job_assistant_ads') }}
    where application_url like 'https://%'
),
filtered_domain_candidates as (
    select dc.organisation_number, dc.domain, dc.priority
    from domain_candidates as dc
    where dc.organisation_number is not null
      and dc.domain <> ''
      and regexp_matches(dc.domain, '^[a-z0-9](?:[a-z0-9-]{0,61}[a-z0-9])?(?:\.[a-z0-9](?:[a-z0-9-]{0,61}[a-z0-9])?)+$')
      and not exists (
          select 1 from blocked_hosts as bh
          where dc.domain = bh.host or dc.domain like '%.' || bh.host
      )
),
shared_portals as (
    -- Hosts attributed to 3+ distinct legal entities are almost always third-party ATS/agency portals.
    select domain
    from filtered_domain_candidates
    group by domain
    having count(distinct organisation_number) >= 3
),
domains as (
    select f.organisation_number, f.domain
    from filtered_domain_candidates as f
    left join shared_portals as sp using (domain)
    where sp.domain is null
    group by f.organisation_number, f.domain, f.priority
    qualify row_number() over (partition by f.organisation_number order by f.priority asc, count(*) desc, f.domain asc) = 1
),
keys as (
    select organisation_number from register
    union select organisation_number from api
    union select organisation_number from report
    union select organisation_number from kind
    union select organisation_number from domains
)
select
    keys.organisation_number,
    coalesce(api.legal_name, register.legal_name) as legal_name,
    register.trade_name,
    domains.domain,
    coalesce(api.legal_form, register.legal_form) as legal_form,
    coalesce(api.active, register.active) as active,
    api.registered_date,
    coalesce(api.insolvency_warning, false) as insolvency_warning,
    api.deregistered_reason,
    api.business_description,
    api.hq_city,
    coalesce(api.sni_code, register.sni_code) as sni_code,
    coalesce(api.sni_text, register.sni_text) as sni_text,
    register.section_code,
    register.section_text,
    report.report_year_end,
    report.revenue,
    report.profit,
    report.employees,
    kind.kind,
    coalesce(kind.intermediary, false) or coalesce(coalesce(api.sni_code, register.sni_code) like '78%', false) as intermediary
from keys
left join register using (organisation_number)
left join api using (organisation_number)
left join report using (organisation_number)
left join kind using (organisation_number)
left join domains using (organisation_number)
where keys.organisation_number is not null
