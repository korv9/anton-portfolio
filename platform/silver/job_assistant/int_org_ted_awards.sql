-- Silver: one row per TED contract award notice and winning organisation, keyed by the winner's
-- organisation number (a foreign or personal identifier is left out).
--
-- result_source eforms: from the notice's eForms results (stg_ted_results), lot by lot. search: the
-- notice's XML is not read yet, so only the search answer's unpaired lists are known (stg_ted_awards).
--
-- Dates, by what they mean:
--   published_date        the notice's publication in TED: the first day the award was public, the
--                         date to use when looking back at what was known on a day
--   winner_decision_date  the earliest award decision (BT-1451) of the organisation's contracts
--   contract_signed_date  the earliest signing (BT-145) of the organisation's contracts
-- Values: awarded_value is the sum of the organisation's own winning tenders (BT-720), only when
-- every one states a value in one currency and was tendered by the organisation alone. A
-- consortium's tender, a notice without tender values or the notice total is never put on one
-- winner; notice_value is the notice's total (BT-161) for the whole notice.
with lines as (
    select * from {{ ref('int_ted_award_lines') }}
    where lot_status = 'selec-w' and tender_id is not null
),
eforms as (
    select
        publication_number,
        organisation_number,
        min(published_date) as published_date,
        min(winner_decision_date) as winner_decision_date,
        min(contract_signed_date) as contract_signed_date,
        count(distinct lot_id) as lots_won,
        bool_or(is_framework_agreement) as is_framework_agreement,
        case when count(*) = count(tender_value) and count(distinct tender_currency) = 1 and max(party_size) = 1
            then sum(tender_value) end as awarded_value,
        case when count(*) = count(tender_value) and count(distinct tender_currency) = 1 and max(party_size) = 1
            then min(tender_currency) end as awarded_value_currency,
        min(tenderer_name) as winner_name,
        min(buyer_organisation_number) as buyer_organisation_number,
        min(buyer_name) as buyer_name,
        min(notice_value) as notice_value,
        min(notice_currency) as notice_currency,
        min(first_observed) as first_observed,
        -- The lots it won, with the lot's title where the eForms notice gives one.
        list_sort(list(distinct {'lot_id': lot_id, 'title': lot_title})) as lots,
        -- Where the lots it won are performed (NUTS code or anyw-cou), not where buyer or supplier sit.
        list_distinct(flatten(list(places))) as places
    from lines
    where organisation_number is not null
    group by 1, 2
),
eforms_winners as (
    select publication_number, count(distinct coalesce(organisation_number, tenderer_raw, tenderer_ref)) as winners_on_notice
    from lines group by 1
),
search as (
    select
        *,
        {{ organisation_number('winner_raw') }} as organisation_number,
        {{ organisation_number('buyer_raw') }} as buyer_organisation_number
    from {{ ref('stg_ted_awards') }}
),
search_only as (
    select
        publication_number,
        organisation_number,
        min(published_date) as published_date,
        cast(null as date) as winner_decision_date,
        cast(null as date) as contract_signed_date,
        cast(null as bigint) as lots_won,
        cast(null as boolean) as is_framework_agreement,
        cast(null as double) as awarded_value,
        cast(null as varchar) as awarded_value_currency,
        min(winner_name) as winner_name,
        min(buyer_organisation_number) as buyer_organisation_number,
        min(buyer_name) as buyer_name,
        min(notice_value) as notice_value,
        min(currency) as notice_currency,
        cast(null as timestamp) as first_observed,
        cast(null as struct(lot_id varchar, title varchar)[]) as lots,
        cast(null as struct(nuts varchar, anywhere varchar, city varchar)[]) as places,
        max(winners_on_notice) as winners_on_notice
    from search
    where organisation_number is not null
      and publication_number not in (select publication_number from {{ ref('stg_ted_results') }})
    group by 1, 2
),
cpv as (
    select publication_number, min(cpv_codes) as cpv_codes, min(ojs_number) as ojs_number,
           min(notice_title) as notice_title, min(notice_text) as notice_text
    from {{ ref('stg_ted_awards') }} group by 1
),
skills as (
    -- The technologies the procurement documents name (int_ted_notice_skills), with the words found.
    select publication_number, list({'skill': skill, 'matched': matched} order by skill) as notice_skills
    from {{ ref('int_ted_notice_skills') }} group by 1
)
select e.*, w.winners_on_notice, c.cpv_codes, c.ojs_number, c.notice_title, c.notice_text, k.notice_skills,
       'eforms' as result_source
from eforms as e
join eforms_winners as w using (publication_number)
left join cpv as c using (publication_number)
left join skills as k using (publication_number)
union all by name
select s.*, c.cpv_codes, c.ojs_number, c.notice_title, c.notice_text, k.notice_skills, 'search' as result_source
from search_only as s
left join cpv as c using (publication_number)
left join skills as k using (publication_number)
