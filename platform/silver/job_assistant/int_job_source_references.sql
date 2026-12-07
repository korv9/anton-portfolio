-- Silver: bridge of every source listing linked to a canonical job (unnested from int_canonical_jobs).
{{ config(materialized='table') }}
with expanded as (
    select
        canonical_job_id,
        unnest(cast(json(sources_json) as json[])) as ref_obj
    from {{ ref('int_canonical_jobs') }}
    where sources_json is not null
)
select
    canonical_job_id,
    ref_obj ->> 'source' as source,
    ref_obj ->> 'source_id' as external_job_id,
    ref_obj ->> 'url' as source_url,
    ref_obj ->> 'application_url' as application_url,
    ref_obj ->> 'match_evidence' as match_rule,
    try_cast(ref_obj ->> 'match_confidence' as double) as match_confidence,
    ref_obj ->> 'first_seen' as first_seen_at,
    ref_obj ->> 'last_seen' as last_seen_at,
    coalesce(try_cast(ref_obj ->> 'is_active' as boolean), true) as is_active
from expanded
qualify row_number() over (
    partition by canonical_job_id, ref_obj ->> 'source', ref_obj ->> 'source_id'
    order by try_cast(ref_obj ->> 'match_confidence' as double) desc nulls last,
             ref_obj ->> 'first_seen' asc nulls last
) = 1
