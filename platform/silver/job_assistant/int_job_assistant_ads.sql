-- Silver: every JobTech ad the job assistant has seen, with canonical Stockholm-time expiry and
-- open status. Materialised as a table so downstream marts read one parsed copy of ads.json.
{{ config(materialized='table') }}
with base as (
    select
        ad_id,
        headline,
        employer,
        organisation_number,
        municipality,
        region,
        country_code,
        occupation,
        employment_type,
        working_hours,
        workplace_model,
        description,
        text_origin,
        contact_redactions,
        must_have,
        nice_to_have,
        source_url,
        application_url,
        application_deadline,
        published,
        changed,
        first_seen,
        removed_at,
        duplicate_of,
        content_hash,
        history,
        source_file,
        ingested_at,
        coalesce(
            application_deadline < cast(timezone('Europe/Stockholm', now()) as timestamp),
            false
        ) as expired
    from {{ ref('stg_job_assistant_ads') }}
)
select
    *,
    (removed_at is null and not expired) as is_open
from base
