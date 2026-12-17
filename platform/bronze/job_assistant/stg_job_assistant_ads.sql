-- One row per JobTech ad id the job assistant has seen. Source times without an offset are
-- Stockholm local time, as JobTech writes them; first_seen is the UTC time of the fetch.
select
    json ->> 'id' as ad_id,
    json ->> 'headline' as headline,
    json ->> 'employer' as employer,
    json ->> 'organisation_number' as organisation_number,
    json ->> 'municipality' as municipality,
    json ->> 'region' as region,
    json ->> 'country_code' as country_code,
    json ->> 'occupation' as occupation,
    json ->> 'employment_type' as employment_type,
    json ->> 'working_hours' as working_hours,
    json ->> 'workplace_model' as workplace_model,
    json ->> 'description' as description,
    json ->> 'text_origin' as text_origin,
    cast(json ->> 'contact_redactions' as integer) as contact_redactions,
    coalesce(from_json(json -> 'must_have', '["VARCHAR"]'), []) as must_have,
    coalesce(from_json(json -> 'nice_to_have', '["VARCHAR"]'), []) as nice_to_have,
    json ->> 'source_url' as source_url,
    json ->> 'application_url' as application_url,
    try_cast(json ->> 'application_deadline' as timestamp) as application_deadline,
    try_cast(json ->> 'published' as timestamp) as published,
    try_cast(json ->> 'changed' as timestamp) as changed,
    cast(json ->> 'first_seen' as timestamptz) as first_seen,
    case
        when regexp_matches(coalesce(json ->> 'removed_at', ''), '(Z|[+-][0-9]{2}:[0-9]{2})$')
        then cast(try_cast(json ->> 'removed_at' as timestamptz) at time zone 'Europe/Stockholm' as timestamp)
        else try_cast(json ->> 'removed_at' as timestamp)
    end as removed_at,
    json ->> 'duplicate_of' as duplicate_of,
    json ->> 'content_hash' as content_hash,
    json -> 'history' as history,
    cast(null as varchar) as source_file,
    coalesce(
        list_max(list_transform(
            coalesce(from_json(json -> 'history', '[{"at": "VARCHAR"}]'), []),
            lambda h: try_cast(h.at as timestamptz)
        )),
        try_cast(json ->> 'first_seen' as timestamptz)
    ) as ingested_at
from {{ source('job_assistant', 'ads') }}
