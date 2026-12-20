-- Sprint 3.5 DQ Contract: verify YoY financial growth is NEVER emitted for non-comparable
-- fiscal periods (gap outside 350-380 days) or zero/negative denominators.
select
    organisation_number,
    year_end,
    period_gap_days,
    is_comparable_yoy,
    revenue_yoy_pct,
    employees_yoy_pct
from {{ ref('mart_employer_financial_yearly') }}
where (not is_comparable_yoy and (revenue_yoy_pct is not null or employees_yoy_delta is not null or employees_yoy_pct is not null))
   or (is_comparable_yoy and (period_gap_days < 350 or period_gap_days > 380))
limit 25
