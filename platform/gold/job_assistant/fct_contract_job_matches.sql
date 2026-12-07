-- Gold: explainable contract-to-job matches between TED awards and canonical jobs.
-- Always distinguishes verified references from statistical/inferred indications (never causality).
{{ config(materialized='table') }}
select
    cast(match_id as varchar) as match_id,
    cast(publication_number as varchar) as publication_number,
    cast(canonical_job_id as varchar) as canonical_job_id,
    cast(organisation_number as varchar) as organisation_number,
    cast(award_ref_date as date) as award_ref_date,
    cast(job_published_date as date) as job_published_date,
    cast(days_after_award as integer) as days_after_award,
    cast(org_exact_match as boolean) as org_exact_match,
    cast(temporal_proximity_score as double) as temporal_proximity_score,
    cast(skill_overlap_score as double) as skill_overlap_score,
    cast(matched_skills_json as varchar) as matched_skills_json,
    cast(role_cpv_alignment_score as double) as role_cpv_alignment_score,
    cast(geography_match_score as double) as geography_match_score,
    cast(match_score as double) as match_score,
    cast(evidence_tier as varchar) as evidence_tier,
    cast(explanation as varchar) as explanation
from {{ ref('int_contract_job_matches') }}
