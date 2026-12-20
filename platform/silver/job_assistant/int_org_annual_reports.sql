-- Silver: normalized annual report observations per (organisation_number, year_end)
-- sourced from Bolagsverket public bulk iXBRL archives.
with cleaned as (
    select
        {{ organisation_number('organisation_number_raw') }} as organisation_number,
        cast(year_end as date) as year_end,
        cast(start_date as date) as start_date,
        cast(revenue as double) as revenue,
        cast(operating_profit as double) as operating_profit,
        cast(profit as double) as profit,
        cast(equity as double) as equity,
        cast(total_assets as double) as total_assets,
        cast(personnel_costs as double) as personnel_costs,
        cast(employees as double) as employees,
        nullif(upper(trim(currency)), '') as currency,
        source_file,
        ingested_at
    from {{ ref('stg_company_annual_reports') }}
    where {{ organisation_number('organisation_number_raw') }} is not null
      and year_end is not null
)
select
    organisation_number,
    year_end,
    start_date,
    revenue,
    operating_profit,
    profit,
    equity,
    total_assets,
    personnel_costs,
    employees,
    currency,
    source_file,
    ingested_at
from cleaned
qualify row_number() over (
    partition by organisation_number, year_end
    order by ingested_at desc nulls last, revenue desc nulls last
) = 1
