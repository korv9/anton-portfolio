-- Silver: the company facts fetched per organisation number, one row each: SCB's register (legal
-- form, active, main SNI code and section), the latest digital annual report (turnover, result,
-- employees) and the employer kind industry.py published. Absent where not fetched.
with register as (
    select {{ organisation_number('organisation_number_raw') }} as organisation_number,
           legal_name, trade_name, legal_form, active, sni_code, sni_text, section_code, section_text
    from {{ ref('stg_company_register') }}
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
    union select organisation_number from report
    union select organisation_number from kind
)
select *
from keys
left join register using (organisation_number)
left join report using (organisation_number)
left join kind using (organisation_number)
where organisation_number is not null
