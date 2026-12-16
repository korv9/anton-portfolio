-- Gold fact: explainable, non-causal contract-to-job matching between TED awards
-- (int_org_ted_awards) and canonical jobs (int_canonical_jobs) for the same legal entity within
-- [-7, +90] days. Stored once in gold (replaces int_contract_job_matches and fct_contract_job_matches).
{{ config(materialized='table') }}
with nuts_map as (
    select * from (values
        ('SE110', 'Stockholms län'), ('SE121', 'Uppsala län'), ('SE122', 'Södermanlands län'),
        ('SE123', 'Östergötlands län'), ('SE124', 'Örebro län'), ('SE125', 'Västmanlands län'),
        ('SE211', 'Jönköpings län'), ('SE212', 'Kronobergs län'), ('SE213', 'Kalmar län'),
        ('SE214', 'Gotlands län'), ('SE221', 'Blekinge län'), ('SE224', 'Skåne län'),
        ('SE231', 'Hallands län'), ('SE232', 'Västra Götalands län'), ('SE311', 'Värmlands län'),
        ('SE312', 'Dalarnas län'), ('SE313', 'Gävleborgs län'), ('SE321', 'Västernorrlands län'),
        ('SE322', 'Jämtlands län'), ('SE331', 'Västerbottens län'), ('SE332', 'Norrbottens län')
    ) as t(nuts, county)
),
awards as (
    select
        publication_number,
        organisation_number,
        coalesce(contract_signed_date, winner_decision_date, published_date) as award_ref_date,
        published_date,
        winner_decision_date,
        contract_signed_date,
        coalesce(is_framework_agreement, false) as is_framework_agreement,
        awarded_value,
        awarded_value_currency,
        cpv_codes,
        places
    from {{ ref('int_org_ted_awards') }}
    where organisation_number is not null
      and coalesce(contract_signed_date, winner_decision_date, published_date) is not null
),
award_counties as (
    select
        a.publication_number,
        a.organisation_number,
        bool_or(p.anywhere in ('anyw-cou', 'anyw-eea', 'anyw') or p.nuts = 'SE') as is_national,
        list_distinct(list(m.county) filter (where m.county is not null)) as counties
    from awards as a,
         unnest(coalesce(a.places, [])) as t(p)
    left join nuts_map as m on m.nuts = p.nuts
    group by 1, 2
),
award_skills as (
    select publication_number, list(distinct skill order by skill) as skills
    from {{ ref('int_ted_notice_skills') }}
    group by 1
),
job_skills as (
    select
        coalesce(a.canonical_job_id, a.external_job_id) as canonical_job_id,
        list(distinct s.skill order by s.skill) as skills
    from {{ ref('int_job_ad') }} as a
    cross join {{ ref('technology_patterns') }} as s
    where a.source = 'platsbanken'
      and a.canonical_job_id is not null
      and not a.is_duplicate
      and regexp_matches(
          lower(concat_ws(' ', a.title, a.description, a.brief, array_to_string(coalesce(a.competencies, []), ' '))),
          s.pattern
      )
    group by 1
),
jobs as (
    select
        c.canonical_job_id,
        c.organisation_number,
        c.headline,
        c.normalized_title,
        c.region,
        c.municipality,
        try_cast(left(c.published_at, 10) as date) as job_published_date,
        c.data_it,
        a.description as ad_description,
        a.ingested_at
    from {{ ref('int_canonical_jobs') }} as c
    left join {{ ref('int_job_assistant_ads') }} as a
      on a.ad_id = c.canonical_job_id
    where c.organisation_number is not null
      and try_cast(left(c.published_at, 10) as date) is not null
),
pairs as (
    select
        aw.publication_number,
        j.canonical_job_id,
        aw.organisation_number,
        aw.award_ref_date,
        j.job_published_date,
        date_diff('day', aw.award_ref_date, j.job_published_date) as days_after_award,
        true as is_org_exact_match,
        coalesce(
            j.ad_description is not null and contains(j.ad_description, aw.publication_number),
            false
        ) as has_explicit_reference,
        coalesce(ask.skills, []) as notice_skills,
        coalesce(jsk.skills, []) as job_skills,
        list_intersect(coalesce(ask.skills, []), coalesce(jsk.skills, [])) as matched_skills,
        aw.cpv_codes,
        j.normalized_title,
        j.data_it,
        j.region,
        coalesce(ac.is_national, false) as award_is_national,
        coalesce(ac.counties, []) as award_counties,
        j.ingested_at
    from awards as aw
    join jobs as j
      on j.organisation_number = aw.organisation_number
     and date_diff('day', aw.award_ref_date, j.job_published_date) between -7 and 90
    left join award_skills as ask using (publication_number)
    left join job_skills as jsk using (canonical_job_id)
    left join award_counties as ac
      on ac.publication_number = aw.publication_number
     and ac.organisation_number = aw.organisation_number
),
scored as (
    select
        publication_number,
        canonical_job_id,
        organisation_number,
        award_ref_date,
        job_published_date,
        days_after_award,
        is_org_exact_match,
        has_explicit_reference,
        case
            when days_after_award between 0 and 30 then 1.0
            when days_after_award between 31 and 60 then 0.75
            when days_after_award between 61 and 90 then 0.50
            else 0.60
        end::double as temporal_proximity_score,
        case
            when len(notice_skills) > 0 then least(1.0, round(len(matched_skills)::double / len(notice_skills), 3))
            else 0.0
        end::double as skill_overlap_score,
        cast(to_json(matched_skills) as varchar) as matched_skills_json,
        case
            when array_to_string(coalesce(cpv_codes, []), ' ') like '%7231%'
                 or array_to_string(coalesce(cpv_codes, []), ' ') like '%7232%'
                 or array_to_string(coalesce(cpv_codes, []), ' ') like '%7230%'
                then case when regexp_matches(coalesce(normalized_title, ''), 'data|analyt|bi|ml|ai|scientist') then 1.0 when data_it then 0.6 else 0.0 end
            when array_to_string(coalesce(cpv_codes, []), ' ') like '%72%'
                 or array_to_string(coalesce(cpv_codes, []), ' ') like '%48%'
                then case when data_it then 0.8 else 0.2 end
            else 0.0
        end::double as role_cpv_alignment_score,
        case
            when region is not null and list_contains(award_counties, region) then 1.0
            when award_is_national then 0.7
            else 0.0
        end::double as geography_match_score,
        ingested_at
    from pairs
)
select
    cast({{ surrogate_key(['publication_number', 'canonical_job_id']) }} as varchar) as match_sk,
    cast(publication_number as varchar) as publication_number,
    cast(canonical_job_id as varchar) as canonical_job_id,
    cast({{ organisation_sk('organisation_number', 'cast(null as varchar)') }} as varchar) as organisation_sk,
    cast(organisation_number as varchar) as organisation_number,
    cast(award_ref_date as date) as award_ref_date,
    cast(job_published_date as date) as job_published_date,
    cast(days_after_award as integer) as days_after_award,
    cast(is_org_exact_match as boolean) as is_org_exact_match,
    cast(temporal_proximity_score as double) as temporal_proximity_score,
    cast(skill_overlap_score as double) as skill_overlap_score,
    cast(matched_skills_json as varchar) as matched_skills_json,
    cast(role_cpv_alignment_score as double) as role_cpv_alignment_score,
    cast(geography_match_score as double) as geography_match_score,
    cast(
        case
            when has_explicit_reference then 1.0
            else round(
                0.30 * temporal_proximity_score
                + 0.30 * skill_overlap_score
                + 0.20 * role_cpv_alignment_score
                + 0.20 * geography_match_score,
                3
            )
        end as double
    ) as match_score,
    cast(
        case
            when has_explicit_reference then 'verified_reference'
            when (
                0.30 * temporal_proximity_score
                + 0.30 * skill_overlap_score
                + 0.20 * role_cpv_alignment_score
                + 0.20 * geography_match_score
            ) >= 0.60 then 'strong_inferred'
            else 'weak_inferred'
        end as varchar
    ) as evidence_tier,
    cast(
        case
            when has_explicit_reference
                then 'Verified reference: ad text explicitly mentions TED notice ' || publication_number || '.'
            else 'Statistical/inferred indication (not proven causality): same legal entity within '
                 || cast(days_after_award as varchar) || 'd of TED award ' || publication_number
                 || ' (time=' || cast(temporal_proximity_score as varchar)
                 || ', skills=' || cast(skill_overlap_score as varchar)
                 || ', role=' || cast(role_cpv_alignment_score as varchar)
                 || ', geo=' || cast(geography_match_score as varchar) || ').'
        end as varchar
    ) as explanation,
    cast(ingested_at as timestamptz) as ingested_at,
    cast('{{ run_started_at }}' as timestamptz) as built_at
from scored
