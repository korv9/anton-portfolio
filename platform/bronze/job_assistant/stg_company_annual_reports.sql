-- One row per employer and financial year from Bolagsverket's digital annual reports
-- (annual_reports.py): net turnover, the year's result and average employees, where reported.
with file as (
    select json -> 'companies' as companies
    from {{ raw_or_empty('job_assistant_companies', 'annual_reports', 'job_assistant/annual_reports.json') }}
),
numbers as (
    select companies, unnest(json_keys(companies)) as number from file
),
years as (
    select number, companies -> number as periods, unnest(json_keys(companies -> number)) as year_end
    from numbers
)
select
    number as organisation_number_raw,
    cast(year_end as date) as year_end,
    try_cast(periods -> year_end ->> 'revenue' as double) as revenue,
    try_cast(periods -> year_end ->> 'profit' as double) as profit,
    try_cast(periods -> year_end ->> 'employees' as double) as employees
from years
