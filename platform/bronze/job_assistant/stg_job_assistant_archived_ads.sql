-- One row per Data/IT ad of JobTech's archives in the window (history.py), as ads.project wrote it.
-- A later archive replaces an earlier one's copy of the same ad id.
with src as (
    select
        json,
        filename,
        {{ raw_source_file('filename') }} as source_file
    from {{ raw_or_empty('job_assistant_history', 'archived_ads', 'job_assistant/history/*.jsonl.gz') }}
    qualify row_number() over (partition by json ->> 'id' order by filename desc) = 1
)
select
    src.json ->> 'id' as ad_id,
    regexp_extract(src.filename, '([^/\\]+)\.jsonl\.gz$', 1) as archive,
    src.json ->> 'headline' as headline,
    src.json ->> 'employer' as employer,
    src.json ->> 'organisation_number' as organisation_number_raw,
    src.json ->> 'municipality' as municipality,
    src.json ->> 'region' as region,
    src.json ->> 'workplace_model' as workplace_model,
    src.json ->> 'role' as role,
    -- The technologies history.py tagged it with, by the seed vocabulary (technology_patterns.csv).
    coalesce(from_json(src.json -> 'features', '["VARCHAR"]'), []) as features,
    try_cast(src.json ->> 'published' as timestamp) as published,
    src.json ->> 'duplicate_key' as duplicate_key,
    src.source_file,
    rf.fetched_at as ingested_at
from src
left join {{ ref('stg_raw_file') }} as rf using (source_file)
