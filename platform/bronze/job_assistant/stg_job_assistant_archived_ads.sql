-- One row per Data/IT ad of JobTech's archives in the window (history.py), as ads.project wrote it.
-- A later archive replaces an earlier one's copy of the same ad id.
select
    json ->> 'id' as ad_id,
    regexp_extract(filename, '([^/\\]+)\.jsonl\.gz$', 1) as archive,
    json ->> 'headline' as headline,
    json ->> 'employer' as employer,
    json ->> 'organisation_number' as organisation_number_raw,
    json ->> 'municipality' as municipality,
    json ->> 'region' as region,
    json ->> 'workplace_model' as workplace_model,
    json ->> 'role' as role,
    -- The technologies history.py tagged it with, by the seed vocabulary (technology_patterns.csv).
    coalesce(from_json(json -> 'features', '["VARCHAR"]'), []) as features,
    try_cast(json ->> 'published' as timestamp) as published,
    json ->> 'duplicate_key' as duplicate_key
from {{ raw_or_empty('job_assistant_history', 'archived_ads', 'job_assistant/history/*.jsonl.gz') }}
qualify row_number() over (partition by json ->> 'id' order by filename desc) = 1
