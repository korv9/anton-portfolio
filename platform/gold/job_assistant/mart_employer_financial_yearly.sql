-- Gold mart: multi-year financial & workforce history per Swedish legal entity,
-- with strict comparability guards (350-380 day reporting gap, positive baselines,
-- no implicit zero-fill of NULLs, no division by zero).
{{ config(materialized='table') }}

with ordered as (
    select
        r.organisation_number,
        r.year_end,
        cast(extract(year from r.year_end) as integer) as fiscal_year,
        r.revenue,
        r.profit,
        r.employees,
        lag(r.year_end) over (partition by r.organisation_number order by r.year_end) as prev_year_end,
        lag(r.revenue) over (partition by r.organisation_number order by r.year_end) as prev_revenue,
        lag(r.profit) over (partition by r.organisation_number order by r.year_end) as prev_profit,
        lag(r.employees) over (partition by r.organisation_number order by r.year_end) as prev_employees,
        r.ingested_at
    from {{ ref('int_org_annual_reports') }} as r
),
enriched as (
    select
        o.organisation_number,
        d.organisation_sk,
        o.year_end,
        o.fiscal_year,
        o.revenue,
        o.profit,
        o.employees,
        -- Profit margin gated at >= 100,000 SEK revenue to exclude inactive/unscaled shell artifacts
        case
            when o.revenue is not null and o.revenue >= 100000 and o.profit is not null
                then round(o.profit / o.revenue, 4)
        end as profit_margin,
        case
            when o.revenue is not null and o.revenue >= 100000 and o.employees is not null and o.employees > 0
                then round(o.revenue / o.employees, 0)
        end as revenue_per_employee,
        o.prev_year_end,
        case
            when o.prev_year_end is not null
                then cast(date_diff('day', o.prev_year_end, o.year_end) as integer)
        end as period_gap_days,
        coalesce(
            o.prev_year_end is not null
            and date_diff('day', o.prev_year_end, o.year_end) between 350 and 380,
            false
        ) as is_comparable_yoy,
        o.prev_revenue,
        o.prev_employees,
        o.ingested_at
    from ordered as o
    join {{ ref('dim_organisation') }} as d
      on d.organisation_number = o.organisation_number
     and not d.is_unknown
)
select
    cast(organisation_sk as varchar) as organisation_sk,
    cast(organisation_number as varchar) as organisation_number,
    cast(year_end as date) as year_end,
    cast(fiscal_year as integer) as fiscal_year,
    cast(revenue as double) as revenue,
    cast(profit as double) as profit,
    cast(employees as double) as employees,
    cast(profit_margin as double) as profit_margin,
    cast(revenue_per_employee as double) as revenue_per_employee,
    cast(prev_year_end as date) as prev_year_end,
    cast(period_gap_days as integer) as period_gap_days,
    cast(is_comparable_yoy as boolean) as is_comparable_yoy,
    cast(
        case
            when is_comparable_yoy
                 and prev_revenue is not null and prev_revenue >= 100000
                 and revenue is not null and revenue >= 100000
                then round((revenue - prev_revenue) / prev_revenue, 4)
        end as double
    ) as revenue_yoy_pct,
    cast(
        case
            when is_comparable_yoy
                 and prev_employees is not null and employees is not null
                then round(employees - prev_employees, 1)
        end as double
    ) as employees_yoy_delta,
    cast(
        case
            when is_comparable_yoy
                 and prev_employees is not null and prev_employees > 0
                 and employees is not null and employees >= 0
                then round((employees - prev_employees) / prev_employees, 4)
        end as double
    ) as employees_yoy_pct,
    cast(ingested_at as timestamptz) as ingested_at,
    cast('{{ run_started_at }}' as timestamptz) as built_at
from enriched
