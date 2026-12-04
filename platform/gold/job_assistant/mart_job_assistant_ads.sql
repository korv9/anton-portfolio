-- The public ad list: every current ad and those removed in the last 30 days, without the text.
-- expired: the application deadline, a Stockholm local timestamp (JobTech gives 23:59:59), has passed.
{{ config(materialized='table') }}
select
    ad_id, headline, employer, organisation_number, municipality, region, occupation,
    employment_type, working_hours, workplace_model, published, changed, first_seen, application_deadline,
    removed_at, duplicate_of, source_url, application_url, content_hash, expired
from {{ ref('int_job_assistant_ads') }}
where removed_at is null
   or removed_at >= cast(timezone('Europe/Stockholm', now()) as timestamp) - interval 30 days
