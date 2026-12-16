-- Singular test: verify that every source listing (source, external_job_id) in
-- int_canonical_jobs.sources_json belongs to at most one canonical_job_id.
with unpacked as (
    select
        c.canonical_job_id,
        json_extract_string(s.item, '$.source') as source,
        json_extract_string(s.item, '$.source_id') as external_job_id
    from {{ ref('int_canonical_jobs') }} as c,
         unnest(from_json(c.sources_json, '["JSON"]')) as s(item)
    where json_extract_string(s.item, '$.source') is not null
      and json_extract_string(s.item, '$.source_id') is not null
)
select
    source,
    external_job_id,
    count(distinct canonical_job_id) as canonical_count
from unpacked
group by 1, 2
having count(distinct canonical_job_id) > 1
