-- Gold fact: one row per TED public IT award notice and winning Swedish legal entity.
-- Replaces fct_org_ted_awards with standardized column names, JSON-serialized nested arrays,
-- and enforced contract.
{{ config(materialized='table') }}
select
    cast(publication_number as varchar) as publication_number,
    cast({{ organisation_sk('organisation_number', 'winner_name') }} as varchar) as organisation_sk,
    cast(organisation_number as varchar) as organisation_number,
    cast(published_date as date) as published_date,
    cast(winner_decision_date as date) as winner_decision_date,
    cast(contract_signed_date as date) as contract_signed_date,
    cast(lots_won as bigint) as lot_count,
    cast(is_framework_agreement as boolean) as is_framework_agreement,
    cast(awarded_value as double) as awarded_value,
    cast(awarded_value_currency as varchar) as awarded_value_currency,
    cast(winner_name as varchar) as winner_name,
    cast(buyer_organisation_number as varchar) as buyer_organisation_number,
    cast(buyer_name as varchar) as buyer_name,
    cast(notice_value as double) as notice_value,
    cast(notice_currency as varchar) as notice_currency,
    cast(first_observed as timestamp) as first_observed_at,
    cast(to_json(lots) as varchar) as lots_json,
    cast(to_json(places) as varchar) as places_json,
    cast(winners_on_notice as bigint) as winners_on_notice,
    cast(cpv_codes as varchar[]) as cpv_codes,
    cast(ojs_number as varchar) as ojs_number,
    cast(notice_title as varchar) as notice_title,
    cast(notice_text as varchar) as notice_text,
    cast(to_json(notice_skills) as varchar) as notice_skills_json,
    cast(result_source as varchar) as result_source,
    cast('{{ run_started_at }}' as timestamptz) as built_at
from {{ ref('int_org_ted_awards') }}
