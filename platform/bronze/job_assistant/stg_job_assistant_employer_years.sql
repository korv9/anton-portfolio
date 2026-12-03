-- Data/IT ads per organisation number and publication year, per archive (history.py counts every
-- archive from 2021 once: the year's file or its quarters, never both).
-- A map's entries give one object per key. Unnesting json_keys beside the whole file, or json_each
-- (which returns the root document on every row), carried the file on every row and ran the
-- refresh out of memory.
with files as (
    select json, regexp_extract(filename, '([^/\\]+)\.json$', 1) as archive
    from {{ raw_or_empty('job_assistant_history', 'employer_years', 'job_assistant/history/employer_years/*.json') }}
)
select
    archive,
    n.key as organisation_number_raw,
    y.key as year,
    y.value as ads
from (select archive, unnest(map_entries(cast(json as map(varchar, map(varchar, integer))))) as n from files),
    unnest(map_entries(n.value)) as t(y)
