-- One row per JSearch job and daily snapshot (jsearch.py).
select
    coalesce(
        try_cast(json ->> 'day' as date),
        try_cast(regexp_extract(filename, '([0-9]{4}-[0-9]{2}-[0-9]{2})\.jsonl\.gz$', 1) as date)
    ) as snapshot_date,
    json ->> 'id' as jsearch_id,
    json ->> 'employer' as employer,
    json ->> 'organisation_number' as organisation_number_raw,
    json ->> 'title' as title,
    json ->> 'city' as city,
    json ->> 'country' as country,
    try_cast(json ->> 'remote' as boolean) as remote,
    try_cast(json ->> 'posted' as date) as posted,
    try_cast(json ->> 'retrieved_at' as timestamptz) as retrieved_at,
    json ->> 'publisher' as publisher,
    json ->> 'publisher_url' as publisher_url,
    json ->> 'brief' as brief,
    json -> 'apply_options' as apply_options,
    json -> 'links' as links,
    cast(null as varchar) as source_file,
    try_cast(json ->> 'retrieved_at' as timestamptz) as ingested_at
from {{ raw_or_empty('job_jsearch', 'positions', 'job_jsearch/positions/*.jsonl.gz') }}
