{{ config(tags=['ai_act_diffusion']) }}
-- Corpus × term list × term × language × month: documents that use one of the AI Act's own terms, all
-- documents, the share and a three-month rolling share (sums over the window), for the AI Act
-- diffusion clock (docs/research/preregistrations/ai-act-diffusion-preregistration.md). The terms are the kept rows of
-- seeds/cross_domain/ai_act_terms.csv: term_list primary as pre-registered, amended as its
-- 2026-10-22 amendment re-reviewed them (amended_decision). The two lists are side by side,
-- never merged. Only whole months: a corpus's first and last month count
-- only when its documents reach the month's first or last day. The job ads start in January 2020
-- as pre-registered: the 2020 archive also holds a few ads from late 2019 (the export counts them in
-- its departures), whose other ads sit in archives that are not counted. Riksdag speeches and job ads are never
-- added together.
with coverage as (
    select
        corpus,
        greatest(
            case when day(min(first_date)) = 1 then date_trunc('month', min(first_date))
                 else date_trunc('month', min(first_date)) + interval 1 month end,
            case when corpus = 'job_ads' then date '2020-01-01' else date '1900-01-01' end
        ) as first_month,
        case when max(last_date) = last_day(max(last_date)) then date_trunc('month', max(last_date))
             else date_trunc('month', max(last_date)) - interval 1 month end as last_month
    from {{ ref('stg_ai_act_diffusion_sources') }}
    group by corpus
),

months as (
    select corpus, cast(unnest(generate_series(first_month, last_month, interval 1 month)) as date) as month
    from coverage
),

terms as (
    select 'primary' as term_list, term_id, 'sv' as language, term_sv as term
    from {{ ref('ai_act_terms') }} where decision = 'keep'
    union all
    select 'primary', term_id, 'en', term_en from {{ ref('ai_act_terms') }} where decision = 'keep' and en_decision = 'keep'
    union all
    select 'amended', term_id, 'sv', term_sv from {{ ref('ai_act_terms') }} where amended_decision = 'keep'
    union all
    select 'amended', term_id, 'en', term_en
    from {{ ref('ai_act_terms') }} where amended_decision = 'keep' and amended_en_decision = 'keep'
),

grid as (
    select
        m.corpus,
        t.term_list,
        t.term_id,
        t.language,
        t.term,
        m.month,
        coalesce(h.matches, 0) as matches,
        coalesce(d.documents, 0) as documents
    from months as m
    cross join terms as t
    left join {{ ref('stg_ai_act_diffusion_months') }} as d on d.corpus = m.corpus and d.month = m.month
    left join {{ ref('stg_ai_act_diffusion_terms') }} as h
        on h.corpus = m.corpus and h.month = m.month and h.term_list = t.term_list
        and h.term_id = t.term_id and h.language = t.language
)

select
    corpus,
    term_list,
    term_id,
    language,
    term,
    month,
    matches,
    documents,
    matches / nullif(documents, 0) as share,
    sum(matches) over w / nullif(sum(documents) over w, 0) as share_rolling_3m,
    'derived' as content_type
from grid
window w as (partition by corpus, term_list, term_id, language order by month rows between 2 preceding and current row)
