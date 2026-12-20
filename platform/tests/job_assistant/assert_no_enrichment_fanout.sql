-- Sprint 3.4 DQ Contract: verify zero row fanout across Silver -> Gold enrichment boundaries.
-- Returns rows only when a Gold table has more rows than its authoritative Silver source.
with checks as (
    select
        'fact_job_ad_vs_int_job_ad' as check_name,
        (select count(*) from {{ ref('fact_job_ad') }}) as gold_rows,
        (select count(*) from {{ ref('int_job_ad') }}) as silver_rows
    union all
    select
        'dim_job_vs_int_canonical_jobs' as check_name,
        (select count(*) from {{ ref('dim_job') }}) as gold_rows,
        (select count(*) from {{ ref('int_canonical_jobs') }}) as silver_rows
    union all
    select
        'mart_org_current_vs_dim_organisation' as check_name,
        (select count(*) from {{ ref('mart_organisation_current') }}) as gold_rows,
        (select count(*) from {{ ref('dim_organisation') }}) as silver_rows
)
select *
from checks
where (check_name <> 'mart_org_current_vs_dim_organisation' and gold_rows <> silver_rows)
   or (check_name = 'mart_org_current_vs_dim_organisation' and gold_rows > silver_rows)
