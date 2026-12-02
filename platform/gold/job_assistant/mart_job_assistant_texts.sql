-- The full public text (contact details redacted) of every open, non-duplicate ad; export.py writes
-- them to texts-remaining.json.
{{ config(materialized='table') }}
select a.ad_id, a.description, a.text_origin, a.contact_redactions, a.content_hash
from {{ ref('stg_job_assistant_ads') }} as a
join {{ ref('mart_job_assistant_ads') }} as o using (ad_id)
where o.removed_at is null and not o.expired and o.duplicate_of is null
