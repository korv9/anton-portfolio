-- Gold: Market coverage gaps comparing measured canonical jobs against the official Platsbanken
-- reference per region, SNI industry section and occupation (clearly separated as measured source
-- coverage vs official reference).
{{ config(materialized='table') }}
with canonical_open as (
    select
        c.canonical_job_id,
        coalesce(nullif(trim(c.region), ''), 'Okänt län') as region,
        coalesce(nullif(trim(o.section_code), '') || ' — ' || nullif(trim(o.section_text), ''), 'Okänd bransch') as sni_section,
        c.canonical_source,
        c.is_data_it as data_it
    from {{ ref('dim_job') }} as c
    left join {{ ref('dim_organisation') }} as o
      on o.organisation_number = c.organisation_number
    where c.current_status = 'open' and c.is_data_it
),
official_ref as (
    select
        a.ad_id,
        coalesce(nullif(trim(a.region), ''), 'Okänt län') as region,
        coalesce(nullif(trim(o.section_code), '') || ' — ' || nullif(trim(o.section_text), ''), 'Okänd bransch') as sni_section,
        coalesce(nullif(trim(a.occupation), ''), 'Okänt yrke') as occupation
    from {{ ref('int_job_assistant_ads') }} as a
    left join {{ ref('dim_organisation') }} as o
      on o.organisation_number = a.organisation_number
    where a.is_open and a.duplicate_of is null
),
by_region as (
    select
        'region' as dimension_type,
        coalesce(c.region, r.region) as dimension_key,
        coalesce(c.measured_canonical_jobs, 0)::bigint as measured_canonical_jobs,
        coalesce(c.non_platsbanken_jobs, 0)::bigint as non_platsbanken_jobs,
        coalesce(r.official_reference_ads, 0)::bigint as official_reference_ads
    from (
        select region, count(*) as measured_canonical_jobs,
               count(*) filter (where canonical_source <> 'platsbanken') as non_platsbanken_jobs
        from canonical_open group by 1
    ) as c
    full outer join (
        select region, count(*) as official_reference_ads
        from official_ref group by 1
    ) as r on c.region = r.region
),
by_sni as (
    select
        'sni_section' as dimension_type,
        coalesce(c.sni_section, r.sni_section) as dimension_key,
        coalesce(c.measured_canonical_jobs, 0)::bigint as measured_canonical_jobs,
        coalesce(c.non_platsbanken_jobs, 0)::bigint as non_platsbanken_jobs,
        coalesce(r.official_reference_ads, 0)::bigint as official_reference_ads
    from (
        select sni_section, count(*) as measured_canonical_jobs,
               count(*) filter (where canonical_source <> 'platsbanken') as non_platsbanken_jobs
        from canonical_open group by 1
    ) as c
    full outer join (
        select sni_section, count(*) as official_reference_ads
        from official_ref group by 1
    ) as r on c.sni_section = r.sni_section
),
by_occupation as (
    select
        'occupation' as dimension_type,
        r.occupation as dimension_key,
        count(distinct c.canonical_job_id)::bigint as measured_canonical_jobs,
        0::bigint as non_platsbanken_jobs,
        count(distinct r.ad_id)::bigint as official_reference_ads
    from official_ref as r
    left join {{ ref('dim_job') }} as c
      on c.canonical_job_id = r.ad_id and c.current_status = 'open'
    group by 1, 2
),
unioned as (
    select * from by_region
    union all select * from by_sni
    union all select * from by_occupation
)
select
    cast(dimension_type as varchar) as dimension_type,
    cast(dimension_key as varchar) as dimension_key,
    cast(measured_canonical_jobs as bigint) as measured_canonical_jobs,
    cast(non_platsbanken_jobs as bigint) as non_platsbanken_jobs,
    cast(official_reference_ads as bigint) as official_reference_ads,
    cast(round(measured_canonical_jobs::double / nullif(official_reference_ads, 0), 4) as double) as coverage_ratio,
    cast(
        row_number() over (
            partition by dimension_type
            order by
                (measured_canonical_jobs::double / nullif(official_reference_ads, 0)) asc nulls last,
                official_reference_ads desc,
                dimension_key asc
        ) as integer
    ) as gap_rank
from unioned
where dimension_key is not null and length(trim(dimension_key)) > 0
order by dimension_type, gap_rank
