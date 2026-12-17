-- One row per employer industry.py classified, with whether its class passed the gate.
-- A map's entries give one object per key. Unnesting json_keys beside the whole file, or json_each
-- (which returns the root document on every row), carried the file on every row and ran the
-- refresh out of memory.
with file as (
    select
        json -> 'employers' as employers,
        from_json(json -> 'published', '["VARCHAR"]') as published,
        coalesce(try_cast(json ->> 'updated_at' as timestamptz), try_cast(json ->> 'fetched_at' as timestamptz)) as ingested_at
    from {{ raw_or_empty('job_assistant_companies', 'industry', 'job_assistant/industry.json') }}
),
numbers as (
    select e.key as number, e.value ->> 'industry' as kind, published, ingested_at
    from (select unnest(map_entries(cast(employers as map(varchar, json)))) as e, published, ingested_at from file)
)
select
    number as organisation_number_raw,
    kind,
    coalesce(list_contains(published, kind), false) as kind_published,
    cast(null as varchar) as source_file,
    ingested_at
from numbers
