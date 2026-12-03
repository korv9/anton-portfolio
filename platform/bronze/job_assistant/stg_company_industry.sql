-- One row per employer industry.py classified, with whether its class passed the gate.
with file as (
    select json -> 'employers' as employers, from_json(json -> 'published', '["VARCHAR"]') as published
    from {{ raw_or_empty('job_assistant_companies', 'industry', 'job_assistant/industry.json') }}
),
numbers as (
    select employers, published, unnest(json_keys(employers)) as number from file
)
select
    number as organisation_number_raw,
    employers -> number ->> 'industry' as kind,
    coalesce(list_contains(published, employers -> number ->> 'industry'), false) as kind_published
from numbers
