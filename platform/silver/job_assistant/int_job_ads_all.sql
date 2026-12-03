-- Every Data/IT ad the job search holds, once: the store's (ads.py) and the archives' in the window
-- (history.py), the store's copy winning for an id in both. A copy of another ad (the store's
-- duplicate_of, the archives' duplicate_key) is left out, as features.py counts. The employer is
-- keyed by its legal organisation number; a person's number or none gives null.
-- is_open is the board's rule, the one every open count uses: a store ad, not removed, its
-- application deadline (a Stockholm local timestamp) not passed. Copies are already left out.
with store as (
    select
        ad_id, 'store' as source, organisation_number as organisation_number_raw, employer, headline,
        municipality, region, workplace_model,
        cast(coalesce(published, cast(first_seen as timestamp)) as date) as published_date,
        cast(removed_at as date) as removed_date,
        cast(first_seen as date) as first_seen_date,
        application_deadline
    from {{ ref('stg_job_assistant_ads') }}
    where duplicate_of is null
),
archive as (
    select
        ad_id, 'archive' as source, organisation_number_raw, employer, headline,
        municipality, region, workplace_model,
        cast(published as date) as published_date,
        cast(null as date) as removed_date,
        cast(null as date) as first_seen_date,
        cast(null as timestamp) as application_deadline
    from {{ ref('stg_job_assistant_archived_ads') }}
    where ad_id not in (select ad_id from {{ ref('stg_job_assistant_ads') }}) and published is not null
    qualify row_number() over (partition by coalesce(duplicate_key, ad_id) order by length(ad_id), ad_id) = 1
),
ads as (
    select * from store
    union all
    select * from archive
)
select
    ad_id,
    source,
    {{ organisation_number('organisation_number_raw') }} as organisation_number,
    employer,
    headline,
    municipality,
    region,
    workplace_model,
    published_date,
    removed_date,
    first_seen_date,
    source = 'store' and removed_date is null
        and coalesce(application_deadline >= cast(timezone('Europe/Stockholm', now()) as timestamp), true) as is_open
from ads
