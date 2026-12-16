-- Ads per month and occupation field by conditions of employment, each ad counted once
-- (macros/market.sql), over the months int_market_ads covers. The 2020-2021 archives write
-- employment type and working hours as upper-case codes (VANLIG_ANSTALLNING, HELTID); later
-- archives write labels (Vanlig anställning, Heltid). Both map to the later labels.
with source as (
    select
        month,
        field_id,
        case upper(replace(coalesce(employment_type, ''), ' ', '_'))
            when 'VANLIG_ANSTÄLLNING' then 'Vanlig anställning'
            when 'VANLIG_ANSTALLNING' then 'Vanlig anställning'
            when 'BEHOVSANSTÄLLNING' then 'Behovsanställning'
            when 'BEHOVSANSTALLNING' then 'Behovsanställning'
            when 'SOMMARJOBB' then 'Sommarjobb / feriejobb'
            when 'SOMMARJOBB_/_FERIEJOBB' then 'Sommarjobb / feriejobb'
            when 'ARBETE_UTOMLANDS' then 'Arbete utomlands'
            when 'FERIEJOBB' then 'Sommarjobb / feriejobb'
            when '' then 'Okänd'
            else employment_type
        end as employment_type,
        -- Part of the 2024 archive gives the duration here ("Tillsvidare", "6 månader eller
        -- längre") instead of the working hours; those count as not stated.
        case upper(coalesce(working_hours, ''))
            when 'HELTID' then 'Heltid'
            when 'DELTID' then 'Deltid'
            else 'Okänd'
        end as working_hours,
        experience_required,
        ads,
        vacancies,
        archive,
        ingested_at
    from {{ ref('stg_market_conditions') }}
)
select
    month, field_id, employment_type, working_hours, experience_required,
    sum(ads)::bigint as ads,
    sum(vacancies)::bigint as vacancies,
    max(ingested_at) as ingested_at
from source
where month >= date '2020-01-01'
  and month <= (select max(month) from {{ ref('int_market_ads') }})
  and {{ market_in_own_period('source') }}
group by 1, 2, 3, 4, 5
