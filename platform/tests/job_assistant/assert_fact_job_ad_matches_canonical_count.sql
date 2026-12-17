-- Singular test: verify that distinct non-duplicate canonical_job_id count in fact_job_ad
-- matches the total row count of dim_job.
with fact_count as (
    select count(distinct canonical_job_id) as cnt
    from {{ ref('fact_job_ad') }}
    where not is_duplicate
      and canonical_job_id is not null
),
dim_count as (
    select count(*) as cnt
    from {{ ref('dim_job') }}
)
select
    f.cnt as fact_canonical_count,
    d.cnt as dim_canonical_count
from fact_count as f
cross join dim_count as d
where f.cnt <> d.cnt
