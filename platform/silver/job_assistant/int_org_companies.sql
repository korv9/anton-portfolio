-- Silver: the company facts fetched per organisation number, one row each: SCB's register (legal
-- form, active, main SNI code and section), Bolagsverket's API (founding date, insolvency warning,
-- business description, HQ city), the latest digital annual report (turnover, result, employees)
-- and the employer kind industry.py published. Absent where not fetched.
with register as (
    select {{ organisation_number('organisation_number_raw') }} as organisation_number,
           legal_name, trade_name, legal_form, active, sni_code, sni_text, section_code, section_text
    from {{ ref('stg_company_register') }}
),
api as (
    select {{ organisation_number('organisation_number_raw') }} as organisation_number,
           legal_name, registered_date, legal_form, active, insolvency_warning,
           deregistered_reason, business_description, hq_city, sni_code, sni_text
    from {{ ref('stg_company_api') }}
),
report as (
    select {{ organisation_number('organisation_number_raw') }} as organisation_number,
           year_end as report_year_end, revenue, profit, employees
    from {{ ref('stg_company_annual_reports') }}
    qualify row_number() over (partition by organisation_number_raw order by year_end desc) = 1
),
kind as (
    select {{ organisation_number('organisation_number_raw') }} as organisation_number,
           case when kind_published then kind end as kind,
           coalesce(kind_published and kind = 'intermediary', false) as intermediary
    from {{ ref('stg_company_industry') }}
),
keys as (
    select organisation_number from register
    union select organisation_number from api
    union select organisation_number from report
    union select organisation_number from kind
)
select
    keys.organisation_number,
    coalesce(api.legal_name, register.legal_name) as legal_name,
    register.trade_name,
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
where keys.organisation_number is not null
