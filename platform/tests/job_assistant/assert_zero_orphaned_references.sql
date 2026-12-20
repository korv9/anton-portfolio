-- Sprint 3.4 DQ Contract: verify zero orphaned canonical, organisation, or location references
-- in gold.fact_job_ad.
with orphaned_canonical as (
    select 'orphaned_canonical_job_id' as issue, f.job_ad_sk, f.canonical_job_id as ref_value
    from {{ ref('fact_job_ad') }} as f
    left join {{ ref('dim_job') }} as j on j.canonical_job_id = f.canonical_job_id
    where f.canonical_job_id is not null and j.canonical_job_id is null
),
orphaned_org as (
    select 'orphaned_organisation_sk' as issue, f.job_ad_sk, f.organisation_sk as ref_value
    from {{ ref('fact_job_ad') }} as f
    left join {{ ref('dim_organisation') }} as o on o.organisation_sk = f.organisation_sk
    where f.organisation_sk is not null and o.organisation_sk is null
),
orphaned_location as (
    select 'orphaned_location_sk' as issue, f.job_ad_sk, f.location_sk as ref_value
    from {{ ref('fact_job_ad') }} as f
    left join {{ ref('dim_location') }} as l on l.location_sk = f.location_sk
    where f.location_sk is not null and l.location_sk is null
)
select * from orphaned_canonical
union all
select * from orphaned_org
union all
select * from orphaned_location
limit 25
