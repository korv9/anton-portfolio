-- Gold mart: multi-year financial & workforce history per Swedish legal entity,
-- with 5-state accounting comparability classification (exact vs approx annual periods,
-- non-comparable duration, currency mismatch, insufficient history) and strict positive-baseline guards.
{{ config(materialized='table') }}

with ordered as (
    select
        r.organisation_number,
        r.year_end,
        r.start_date,
        cast(extract(year from r.year_end) as integer) as fiscal_year,
        case
            when r.start_date is not null and r.year_end >= r.start_date
                then cast(date_diff('day', r.start_date, r.year_end) + 1 as integer)
        end as period_days,
        r.currency,
        r.revenue,
        r.operating_profit,
        r.profit,
        r.equity,
        r.total_assets,
        r.personnel_costs,
        r.employees,
        lag(r.year_end) over (partition by r.organisation_number order by r.year_end) as prev_year_end,
        lag(r.start_date) over (partition by r.organisation_number order by r.year_end) as prev_start_date,
        lag(r.currency) over (partition by r.organisation_number order by r.year_end) as prev_currency,
        lag(r.revenue) over (partition by r.organisation_number order by r.year_end) as prev_revenue,
        lag(r.profit) over (partition by r.organisation_number order by r.year_end) as prev_profit,
        lag(r.employees) over (partition by r.organisation_number order by r.year_end) as prev_employees,
        r.ingested_at
    from {{ ref('int_org_annual_reports') }} as r
),
classified as (
    select
        o.organisation_number,
        d.organisation_sk,
        o.year_end,
        o.start_date,
        o.fiscal_year,
        o.period_days,
        case
            when o.prev_start_date is not null and o.prev_year_end >= o.prev_start_date
                then cast(date_diff('day', o.prev_start_date, o.prev_year_end) + 1 as integer)
        end as prev_period_days,
        o.currency,
        o.revenue,
        o.operating_profit,
        o.profit,
        o.equity,
        o.total_assets,
        o.personnel_costs,
        o.employees,
        -- Net profit margin (AretsResultat / Nettoomsattning) gated at >= 100,000 SEK
        case
            when o.revenue is not null and o.revenue >= 100000 and o.profit is not null
                then round(o.profit / o.revenue, 4)
        end as profit_margin,
        -- Operating margin (Rorelseresultat / Nettoomsattning) gated at >= 100,000 SEK
        case
            when o.revenue is not null and o.revenue >= 100000 and o.operating_profit is not null
                then round(o.operating_profit / o.revenue, 4)
        end as operating_margin,
        -- Equity ratio (EgetKapital / Tillgangar) gated at >= 100,000 SEK total assets
        case
            when o.total_assets is not null and o.total_assets >= 100000 and o.equity is not null
                then round(o.equity / o.total_assets, 4)
        end as equity_ratio,
        case
            when o.revenue is not null and o.revenue >= 100000 and o.employees is not null and o.employees > 0
                then round(o.revenue / o.employees, 0)
        end as revenue_per_employee,
        o.prev_year_end,
        case
            when o.prev_year_end is not null
                then cast(date_diff('day', o.prev_year_end, o.year_end) as integer)
        end as period_gap_days,
        o.prev_currency,
        o.prev_revenue,
        o.prev_employees,
        o.ingested_at
    from ordered as o
    join {{ ref('dim_organisation') }} as d
      on d.organisation_number = o.organisation_number
     and not d.is_unknown
),
with_status as (
    select
        *,
        case
            when prev_year_end is null then 'insufficient_history'
            when coalesce(currency, 'SEK') <> coalesce(prev_currency, 'SEK') then 'currency_mismatch'
            when period_gap_days not between 350 and 380
                 or (period_days is not null and period_days not between 350 and 380)
                 or (prev_period_days is not null and prev_period_days not between 350 and 380)
                then 'non_comparable_period'
            when period_days is not null and prev_period_days is not null
                then 'comparable_annual_exact'
            else 'comparable_annual_approx'
        end as comparability_status
    from classified
)
select
    cast(organisation_sk as varchar) as organisation_sk,
    cast(organisation_number as varchar) as organisation_number,
    cast(year_end as date) as year_end,
    cast(start_date as date) as start_date,
    cast(fiscal_year as integer) as fiscal_year,
    cast(period_days as integer) as period_days,
    cast(currency as varchar) as currency,
    cast(revenue as double) as revenue,
    cast(operating_profit as double) as operating_profit,
    cast(profit as double) as profit,
    cast(equity as double) as equity,
    cast(total_assets as double) as total_assets,
    cast(personnel_costs as double) as personnel_costs,
    cast(employees as double) as employees,
    cast(profit_margin as double) as profit_margin,
    cast(operating_margin as double) as operating_margin,
    cast(equity_ratio as double) as equity_ratio,
    cast(revenue_per_employee as double) as revenue_per_employee,
    cast(prev_year_end as date) as prev_year_end,
    cast(period_gap_days as integer) as period_gap_days,
    cast(comparability_status as varchar) as comparability_status,
    cast(comparability_status in ('comparable_annual_exact', 'comparable_annual_approx') as boolean) as is_comparable_yoy,
    cast(
        case
            when comparability_status in ('comparable_annual_exact', 'comparable_annual_approx')
                 and prev_revenue is not null and prev_revenue >= 100000
                 and revenue is not null and revenue >= 100000
                then round((revenue - prev_revenue) / prev_revenue, 4)
        end as double
    ) as revenue_yoy_pct,
    cast(
        case
            when comparability_status in ('comparable_annual_exact', 'comparable_annual_approx')
                 and prev_employees is not null and employees is not null
                then round(employees - prev_employees, 1)
        end as double
    ) as employees_yoy_delta,
    cast(
        case
            when comparability_status in ('comparable_annual_exact', 'comparable_annual_approx')
                 and prev_employees is not null and prev_employees > 0
                 and employees is not null and employees >= 0
                then round((employees - prev_employees) / prev_employees, 4)
        end as double
    ) as employees_yoy_pct,
    cast(ingested_at as timestamptz) as ingested_at,
    cast('{{ run_started_at }}' as timestamptz) as built_at
from with_status
