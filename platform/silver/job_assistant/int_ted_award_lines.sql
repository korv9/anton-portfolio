-- Silver: one row per TED contract award notice, lot result, winning tender and organisation in the
-- tendering party (stg_ted_results), with the tenderer's and buyer's legal organisation numbers
-- (null for a foreign or personal identifier; tenderer_raw and buyer_raw keep what the notice gives).
-- A value of zero or less is a placeholder in eForms ("not stated"), so it is null here; bronze keeps it.
select
    publication_number, procedure_id, notice_type, notice_version, published_date, dispatch_date,
    result_id, lot_id, lot_title, notice_title, source_url, first_observed, places, lot_status, tender_id, party_id, party_size, tenderer_ref, is_group_lead,
    tenderer_raw, tenderer_name, tenderer_country,
    {{ organisation_number('tenderer_raw') }} as organisation_number,
    case when tender_value > 0 then tender_value end as tender_value,
    case when tender_value > 0 then tender_currency end as tender_currency,
    contract_ids, contract_references,
    winner_decision_date, contract_signed_date, is_framework_agreement,
    buyer_raw, buyer_name, {{ organisation_number('buyer_raw') }} as buyer_organisation_number,
    case when notice_value > 0 then notice_value end as notice_value,
    case when notice_value > 0 then notice_currency end as notice_currency,
    case when framework_max_value > 0 then framework_max_value end as framework_max_value,
    case when framework_max_value > 0 then framework_currency end as framework_currency
from {{ ref('stg_ted_results') }}
