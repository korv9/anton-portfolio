-- One row per JobAd Links ad and snapshot day, as the day's extract holds it (links.py). Source
-- times have no offset; JobTech writes them in Stockholm local time.
select
    cast(regexp_extract(filename, '(\d{4}-\d{2}-\d{2})\.jsonl\.gz$', 1) as date) as snapshot_date,
    json ->> 'link_id' as link_id,
    json ->> 'platsbanken_id' as platsbanken_id,
    json ->> 'headline' as headline,
    json ->> 'brief' as brief,
    coalesce(from_json(json -> 'competencies', '["VARCHAR"]'), []) as competencies,
    json ->> 'experience' as experience,
    json ->> 'employer' as employer,
    json ->> 'employer_url' as employer_url,
    json ->> 'municipality' as municipality,
    json ->> 'region' as region,
    json ->> 'country' as country,
    coalesce(from_json(json -> 'municipalities', '["VARCHAR"]'), []) as municipalities,
    json ->> 'ssyk' as ssyk,
    json ->> 'language' as language,
    json ->> 'employment_type' as employment_type,
    json ->> 'scraper' as scraper,
    coalesce(from_json(json -> 'links', '[{"site": "VARCHAR", "url": "VARCHAR"}]'), []) as links,
    try_cast(json ->> 'first_seen' as timestamp) as first_seen,
    try_cast(json ->> 'published' as timestamp) as published,
    try_cast(json ->> 'application_deadline' as timestamp) as application_deadline,
    try_cast(json ->> 'valid_through' as date) as valid_through,
    json ->> 'content_hash' as content_hash
from {{ raw_or_empty('job_links', 'snapshots', 'job_links/data_it/*.jsonl.gz') }}
