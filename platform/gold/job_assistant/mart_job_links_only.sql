-- The current JobAd Links ads that no JobStream ad stands for (int_job_links_dedup match
-- 'links_only'): ads only other job boards carry. Only JobTech's short summary (brief) and its
-- enrichment's competences, not the ad's text: the board links to the boards. organisation_number
-- is the legal entity its employer name ties to in the ad store (fct_org_link_ads), null when the
-- name ties to none or to several, so the employer panel opens only on an unambiguous tie.
{{ config(materialized='table') }}
select
    a.link_id, a.headline, a.employer, a.municipality, a.region, a.employment_type,
    cast(a.published as date) as published, cast(a.first_snapshot as date) as first_seen,
    cast(coalesce(a.application_deadline, a.valid_through) as date) as application_deadline,
    a.brief, a.competencies, a.experience, a.links, o.organisation_number
from {{ ref('int_job_links_ads') }} as a
join {{ ref('int_job_links_dedup') }} as d using (link_id)
left join {{ ref('fct_org_link_ads') }} as o using (link_id)
where d.match = 'links_only' and a.is_current
