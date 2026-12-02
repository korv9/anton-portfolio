-- The current JobAd Links ads that no JobStream ad stands for (int_job_links_dedup match
-- 'links_only'): ads only other job boards carry. Only JobTech's short summary (brief) and its
-- enrichment's competences, not the ad's text: the board links to the boards.
{{ config(materialized='table') }}
select
    a.link_id, a.headline, a.employer, a.municipality, a.region, a.employment_type,
    cast(a.published as date) as published, cast(a.first_snapshot as date) as first_seen,
    cast(coalesce(a.application_deadline, a.valid_through) as date) as application_deadline,
    a.brief, a.competencies, a.experience, a.links
from {{ ref('int_job_links_ads') }} as a
join {{ ref('int_job_links_dedup') }} as d using (link_id)
where d.match = 'links_only' and a.is_current
