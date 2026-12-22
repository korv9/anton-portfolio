-- Singular cross-layer reconciliation test (Sprint 3.9.2):
-- 1. Zero orphaned job_ad_sk in silver.int_job_ad_classifications against silver.int_job_ad.
-- 2. Zero fanout between bronze.stg_company_annual_reports and silver.int_org_annual_reports.
-- 3. Row-count parity between bronze.stg_source_runs and silver.int_source_runs.
with orphan_classifications as (
    select 'orphan_classification_job_ad_sk' as check_name, count(*)::bigint as bad_rows
    from {{ ref('int_job_ad_classifications') }} as c
    left join {{ ref('int_job_ad') }} as a using (job_ad_sk)
    where a.job_ad_sk is null
),
annual_reports_fanout as (
    select
        'annual_reports_silver_fanout' as check_name,
        greatest(
            0::bigint,
            (select count(*)::bigint from {{ ref('int_org_annual_reports') }})
            - (select count(*)::bigint from {{ ref('stg_company_annual_reports') }})
        )::bigint as bad_rows
),
source_runs_parity as (
    select
        'source_runs_bronze_silver_mismatch' as check_name,
        abs(
            (select count(*)::bigint from {{ ref('stg_source_runs') }})
            - (select count(*)::bigint from {{ ref('int_source_runs') }})
        )::bigint as bad_rows
)
select check_name, bad_rows
from (
    select * from orphan_classifications
    union all
    select * from annual_reports_fanout
    union all
    select * from source_runs_parity
)
where bad_rows > 0
