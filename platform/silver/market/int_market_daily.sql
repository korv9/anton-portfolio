-- Silver: daily new ads and vacancies per occupation field from JobTech's stream.
-- The raw file includes a pre-computed 'all' row per day; ads without a known field are
-- derived as 'unknown' = all - sum(known fields) so summing all rows for a day yields the
-- whole market total.
with known_fields as (
    select distinct field_id
    from {{ ref('int_market_ads') }}
    where field_id is not null
),
raw_daily as (
    select
        cast(publication_date as date) as date_day,
        field_id,
        ads::bigint as ad_count,
        vacancies::bigint as vacancy_count,
        ingested_at
    from {{ ref('stg_market_daily') }}
),
per_field as (
    select
        d.date_day,
        d.field_id as occupation_field_id,
        d.ad_count,
        d.vacancy_count,
        d.ingested_at
    from raw_daily as d
    join known_fields as f on f.field_id = d.field_id
),
field_sums as (
    select
        date_day,
        sum(ad_count)::bigint as sum_ads,
        sum(vacancy_count)::bigint as sum_vacancies
    from per_field
    group by 1
),
unknown_rows as (
    select
        a.date_day,
        'unknown' as occupation_field_id,
        greatest(0, a.ad_count - coalesce(s.sum_ads, 0))::bigint as ad_count,
        greatest(0, a.vacancy_count - coalesce(s.sum_vacancies, 0))::bigint as vacancy_count,
        a.ingested_at
    from raw_daily as a
    left join field_sums as s using (date_day)
    where a.field_id = 'all'
      and (a.ad_count - coalesce(s.sum_ads, 0) > 0
           or a.vacancy_count - coalesce(s.sum_vacancies, 0) > 0
           or s.date_day is null)
)
select * from per_field
union all
select * from unknown_rows
