-- Fact: one row per Data/IT ad (store and archives, copies once), keyed to dim_organisation by
-- organisation number and to dim_calendar_day by publication day.
{{ config(materialized='table') }}
select
    ad_id,
    source,
    organisation_number,
    published_date,
    removed_date,
    first_seen_date,
    is_open,
    employer as employer_as_written,
    headline,
    municipality,
    region,
    workplace_model
from {{ ref('int_job_ads_all') }}
