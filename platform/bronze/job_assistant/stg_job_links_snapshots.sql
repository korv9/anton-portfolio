-- One row per JobAd Links ad and snapshot day, as the day's extract holds it (links.py). Source
-- times have no offset; JobTech writes them in Stockholm local time.
with src as (
    select
        json,
        filename,
        {{ raw_source_file('filename') }} as source_file
    from {{ raw_or_empty('job_links', 'snapshots', 'job_links/data_it/*.jsonl.gz') }}
)
select
    cast(regexp_extract(src.filename, '(\d{4}-\d{2}-\d{2})\.jsonl\.gz$', 1) as date) as snapshot_date,
    src.json ->> 'link_id' as link_id,
    src.json ->> 'platsbanken_id' as platsbanken_id,
    src.json ->> 'headline' as headline,
    src.json ->> 'brief' as brief,
    coalesce(from_json(src.json -> 'competencies', '["VARCHAR"]'), []) as competencies,
    src.json ->> 'experience' as experience,
    src.json ->> 'employer' as employer,
    src.json ->> 'employer_url' as employer_url,
    src.json ->> 'municipality' as municipality,
    src.json ->> 'region' as region,
    src.json ->> 'country' as country,
    coalesce(from_json(src.json -> 'municipalities', '["VARCHAR"]'), []) as municipalities,
    src.json ->> 'ssyk' as ssyk,
    src.json ->> 'language' as language,
    src.json ->> 'employment_type' as employment_type,
    src.json ->> 'scraper' as scraper,
    coalesce(from_json(src.json -> 'links', '[{"site": "VARCHAR", "url": "VARCHAR"}]'), []) as links,
    try_cast(src.json ->> 'first_seen' as timestamp) as first_seen,
    try_cast(src.json ->> 'published' as timestamp) as published,
    try_cast(src.json ->> 'application_deadline' as timestamp) as application_deadline,
    try_cast(src.json ->> 'valid_through' as date) as valid_through,
    src.json ->> 'content_hash' as content_hash,
    src.source_file,
    rf.fetched_at as ingested_at
from src
left join {{ ref('stg_raw_file') }} as rf using (source_file)
