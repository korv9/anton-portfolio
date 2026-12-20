-- One row per employer and financial year from Bolagsverket's digital annual reports
-- (annual_reports.py): net turnover, operating profit (EBIT), net income (Årets resultat),
-- equity, total assets, personnel costs, average employees, fiscal start date, and currency.
-- A map's entries give one object per key. Unnesting json_keys beside the whole file, or json_each
-- (which returns the root document on every row), carried the file on every row and ran the
-- refresh out of memory.
with file as (
    select
        json -> 'companies' as companies,
        try_cast(json ->> 'updated_at' as timestamptz) as ingested_at
    from {{ raw_or_empty('job_assistant_companies', 'annual_reports', 'job_assistant/annual_reports.json') }}
),
years as (
    select c.key as number, y.key as year_end, y.value as period, ingested_at
    from (select unnest(map_entries(cast(companies as map(varchar, map(varchar, json))))) as c, ingested_at from file),
        unnest(map_entries(c.value)) as t(y)
)
select
    number as organisation_number_raw,
    cast(year_end as date) as year_end,
    try_cast(period ->> 'start_date' as date) as start_date,
    try_cast(period ->> 'revenue' as double) as revenue,
    try_cast(period ->> 'operating_profit' as double) as operating_profit,
    try_cast(period ->> 'profit' as double) as profit,
    try_cast(period ->> 'equity' as double) as equity,
    try_cast(period ->> 'total_assets' as double) as total_assets,
    try_cast(period ->> 'personnel_costs' as double) as personnel_costs,
    try_cast(period ->> 'employees' as double) as employees,
    nullif(trim(period ->> 'currency'), '') as currency,
    nullif(trim(period ->> 'file'), '') as source_file,
    ingested_at
from years
