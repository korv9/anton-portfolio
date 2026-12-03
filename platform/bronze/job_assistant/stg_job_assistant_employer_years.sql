-- Data/IT ads per organisation number and publication year, per archive (history.py counts every
-- archive from 2021 once: the year's file or its quarters, never both).
with files as (
    select json, regexp_extract(filename, '([^/\\]+)\.json$', 1) as archive
    from {{ raw_or_empty('job_assistant_history', 'employer_years', 'job_assistant/history/employer_years/*.json') }}
),
numbers as (
    select archive, json, unnest(json_keys(json)) as number from files
)
select
    archive,
    number as organisation_number_raw,
    year,
    cast(json -> number ->> year as integer) as ads
from numbers, unnest(json_keys(json -> number)) as t(year)
