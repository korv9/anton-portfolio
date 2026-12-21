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
unique_tenders as (
    -- Deduplicate by tender_id so a single LotTender referenced by multiple LotResult rows is never summed twice.
    select
        publication_number,
        organisation_number,
        tender_id,
        max(tender_value) as tender_value,
        min(tender_currency) as tender_currency,
        max(party_size) as party_size
    from lines
    where organisation_number is not null
    group by 1, 2, 3
),
tender_totals as (
    select
        publication_number,
        organisation_number,
        case when count(*) = count(tender_value) and count(distinct tender_currency) = 1 and max(party_size) = 1
            then sum(tender_value) end as awarded_value,
        case when count(*) = count(tender_value) and count(distinct tender_currency) = 1 and max(party_size) = 1
            then min(tender_currency) end as awarded_value_currency
    from unique_tenders
    group by 1, 2
),
eforms as (
    select
        l.publication_number,
        l.organisation_number,
        min(l.published_date) as published_date,
        min(l.winner_decision_date) as winner_decision_date,
        min(l.contract_signed_date) as contract_signed_date,
        count(distinct l.lot_id) as lots_won,
        bool_or(l.is_framework_agreement) as is_framework_agreement,
        min(tt.awarded_value) as raw_awarded_value,
        min(tt.awarded_value_currency) as raw_awarded_value_currency,
        min(l.tenderer_name) as winner_name,
        min(l.buyer_organisation_number) as buyer_organisation_number,
        min(l.buyer_name) as buyer_name,
        min(l.notice_value) as notice_value,
        min(l.notice_currency) as notice_currency,
        min(l.first_observed) as first_observed,
        -- The lots it won, with the lot's title where the eForms notice gives one.
        list_sort(list(distinct {'lot_id': l.lot_id, 'title': l.lot_title})) as lots,
        -- Where the lots it won are performed (NUTS code or anyw-cou), not where buyer or supplier sit.
        list_distinct(flatten(list(l.places))) as places
    from lines as l
    left join tender_totals as tt using (publication_number, organisation_number)
    where l.organisation_number is not null
    group by 1, 2
),
eforms_winners as (
    select publication_number, count(distinct coalesce(organisation_number, tenderer_raw, tenderer_ref, party_id)) as winners_on_notice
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
),
notice_awarded_totals as (
    -- Detect multi-winner notices where individual tender values repeat the notice total
    -- (even when is_framework_agreement is unflagged in eForms BT-768).
    select
        publication_number,
        sum(raw_awarded_value) as sum_raw_awarded_value
    from eforms
    group by 1
)
-- Multi-supplier framework agreements and over-attributed multi-winner notices often repeat the
-- full notice ceiling on every winner; withhold per-winner awarded_value whenever either holds.
select
    e.* exclude (raw_awarded_value, raw_awarded_value_currency),
    case
        when coalesce(e.is_framework_agreement, false) and w.winners_on_notice > 1 then null
        when w.winners_on_notice > 1
             and e.notice_value is not null and e.notice_value > 0
             and coalesce(nat.sum_raw_awarded_value, 0) > e.notice_value * 1.05 then null
        else e.raw_awarded_value
    end as awarded_value,
    case
        when coalesce(e.is_framework_agreement, false) and w.winners_on_notice > 1 then null
        when w.winners_on_notice > 1
             and e.notice_value is not null and e.notice_value > 0
             and coalesce(nat.sum_raw_awarded_value, 0) > e.notice_value * 1.05 then null
        else e.raw_awarded_value_currency
    end as awarded_value_currency,
    w.winners_on_notice, c.cpv_codes, c.ojs_number, c.notice_title, c.notice_text, k.notice_skills,
    'eforms' as result_source
from eforms as e
join eforms_winners as w using (publication_number)
left join notice_awarded_totals as nat using (publication_number)
left join cpv as c using (publication_number)
left join skills as k using (publication_number)
union all by name
select s.*, c.cpv_codes, c.ojs_number, c.notice_title, c.notice_text, k.notice_skills, 'search' as result_source
from search_only as s
left join cpv as c using (publication_number)
left join skills as k using (publication_number)
