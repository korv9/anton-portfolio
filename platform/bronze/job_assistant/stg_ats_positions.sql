-- One row per open position on a career board and day (ats.py).
select
    cast(json ->> 'day' as date) as day,
    json ->> 'board' as board,
    json ->> 'organisation_number' as organisation_number_raw,
    json ->> 'title' as title,
    json ->> 'location' as location,
    json ->> 'country' as country,
    try_cast(json ->> 'remote' as boolean) as remote,
    try_cast(json ->> 'published' as date) as published,
    json ->> 'url' as url,
    try_cast(json ->> 'sweden' as boolean) as in_sweden,
    try_cast(json ->> 'data_it' as boolean) as data_it
from {{ raw_or_empty('job_ats', 'positions', 'job_ats/positions/*.jsonl.gz') }}
