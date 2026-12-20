-- Silver: normalized annual report observations per (organisation_number, year_end)
-- sourced from Bolagsverket public bulk iXBRL archives (SEK unscaled crowns).
with cleaned as (
    select
        {{ organisation_number('organisation_number_raw') }} as organisation_number,
        cast(year_end as date) as year_end,
        cast(revenue as double) as revenue,
        cast(profit as double) as profit,
        cast(employees as double) as employees,
        ingested_at
    from {{ ref('stg_company_annual_reports') }}
    where {{ organisation_number('organisation_number_raw') }} is not null
      and year_end is not null
)
select
    organisation_number,
    year_end,
    revenue,
    profit,
    employees,
    ingested_at
from cleaned
qualify row_number() over (
    partition by organisation_number, year_end
    order by ingested_at desc nulls last, revenue desc nulls last
) = 1
