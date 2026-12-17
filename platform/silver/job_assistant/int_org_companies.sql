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
domain_candidates as (
    select
        {{ organisation_number('organisation_number_raw') }} as organisation_number,
        lower(regexp_replace(split_part(board, '/', 2), '^www\.', '')) as domain,
        1 as priority
    from {{ ref('stg_ats_boards') }}
    where board like 'teamtailor_custom/%'
    union all
    select
        {{ organisation_number('organisation_number') }} as organisation_number,
        lower(regexp_replace(regexp_extract(application_url, '^https?://([^/?#:]+)', 1), '^www\.', '')) as domain,
        2 as priority
    from {{ ref('stg_job_assistant_ads') }}
    where application_url like 'https://%'
),
domains as (
    select organisation_number, domain
    from domain_candidates
    where organisation_number is not null
      and domain <> ''
      and domain not like '%.teamtailor.com'
      and domain not like '%.greenhouse.io'
      and domain not like '%.lever.co'
      and domain not like '%.ashbyhq.com'
      and domain not like '%.smartrecruiters.com'
      and domain not like '%.recruitee.com'
      and domain not like '%.workable.com'
      and domain not like '%.personio.de'
      and domain not like '%.personio.com'
      and domain not like '%.varbi.com'
      and domain not like '%.myworkdayjobs.com'
      and domain not like '%.jobylon.com'
      and domain not like '%.breezy.hr'
      and domain not like '%.reachmee.com'
      and domain not in (
          'arbetsformedlingen.se', 'linkedin.com', 'se.linkedin.com',
          'thehub.io', 'studentjob.se', 'ledigajobb.se', 'offentligajobb.se',
          'ingenjorsjobb.se', 'indeed.com', 'se.indeed.com'
      )
    group by organisation_number, domain, priority
    qualify row_number() over (partition by organisation_number order by priority asc, count(*) desc, domain asc) = 1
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
    kind.intermediary
from keys
left join register using (organisation_number)
left join api using (organisation_number)
left join report using (organisation_number)
left join kind using (organisation_number)
left join domains using (organisation_number)
where keys.organisation_number is not null
