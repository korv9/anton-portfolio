-- One row per TED contract award notice, lot result, winning tender and organisation in the tendering
-- party (ted_results.py, from the notice's eForms XML). A lot without a winner (lot_status clos-nw
-- or open-nw) keeps one row with no tender. tender_value is the tender's own value (BT-720) as the
-- notice states it; notice_value (BT-161) and framework_max_value (BT-118) belong to the whole
-- notice and repeat on its rows, so they are never summed over rows.
with notices as (
    select
        json ->> 'publication_number' as publication_number,
        json ->> 'notice_type' as notice_type,
        json ->> 'notice_version' as notice_version,
        json ->> 'procedure_id' as procedure_id,
        try_cast(json ->> 'published_date' as date) as published_date,
        try_cast(json ->> 'dispatch_date' as date) as dispatch_date,
        json ->> 'buyers' ->> 0 as buyer_ref,
        try_cast(json -> 'notice_value' ->> 'amount' as double) as notice_value,
        json -> 'notice_value' ->> 'currency' as notice_currency,
        try_cast(json -> 'framework_max_value' ->> 'amount' as double) as framework_max_value,
        json -> 'framework_max_value' ->> 'currency' as framework_currency,
        json,
        {{ raw_source_file('filename') }} as raw_path,
        unnest(from_json(json -> 'lots', '[{"result_id": "VARCHAR", "lot_id": "VARCHAR", "status": "VARCHAR",
            "title": "VARCHAR", "places": [{"nuts": "VARCHAR", "anywhere": "VARCHAR", "city": "VARCHAR"}], "tenders": ["VARCHAR"], "contracts": ["VARCHAR"],
            "framework_max_value": {"amount": "DOUBLE"}}]')) as lot
    from {{ raw_or_empty('ted', 'results', 'ted/results/*.json') }}
),
tenders as (
    select *, unnest(case when len(lot.tenders) = 0 then [null] else lot.tenders end) as tender_id
    from notices
),
parties as (
    select
        *,
        json -> 'tenders' -> tender_id ->> 'party_id' as party_id,
        try_cast(json -> 'tenders' -> tender_id -> 'value' ->> 'amount' as double) as tender_value,
        json -> 'tenders' -> tender_id -> 'value' ->> 'currency' as tender_currency,
        -- Prefer contracts naming this tender directly; fall back to lot-level contracts when
        -- eForms omits per-tender back-references (recovers SettledContract dates & framework flags).
        coalesce(
            nullif(
                list_filter(lot.contracts, lambda c: list_contains(
                    from_json(json -> 'contracts' -> c -> 'tenders', '["VARCHAR"]'), tender_id)),
                []
            ),
            case when tender_id is not null then lot.contracts else [] end
        ) as contract_ids
    from tenders
),
tenderers as (
    select
        *,
        coalesce(len(from_json(json -> 'parties' -> party_id, '[{"org_ref": "VARCHAR"}]')), 0) as party_size,
        -- A winning party the notice names no organisation for (155554-2025) keeps one row with
        -- no tenderer: the winner is unknown, not absent.
        unnest(case when coalesce(len(from_json(json -> 'parties' -> party_id, '[{"org_ref": "VARCHAR"}]')), 0) = 0
                    then [null]
                    else from_json(json -> 'parties' -> party_id, '[{"org_ref": "VARCHAR", "lead": "BOOLEAN"}]')
               end) as tenderer
    from parties
)
select
    publication_number,
    notice_type,
    notice_version,
    procedure_id,
    published_date,
    dispatch_date,
    lot.result_id as result_id,
    lot.lot_id as lot_id,
    lot.title as lot_title,
    -- Where the lot is performed, else where the whole procurement is (ted_results.py performed()).
    coalesce(nullif(lot.places, []), from_json(json -> 'places', '[{"nuts": "VARCHAR", "anywhere": "VARCHAR", "city": "VARCHAR"}]')) as places,
    json ->> 'title' as notice_title,
    json ->> 'source_url' as source_url,
    try_cast(json ->> 'first_observed' as timestamp) as first_observed,
    lot.status as lot_status,
    tender_id,
    tender_value,
    tender_currency,
    party_id,
    party_size,
    tenderer.org_ref as tenderer_ref,
    coalesce(tenderer.lead, false) as is_group_lead,
    json -> 'organisations' -> tenderer.org_ref ->> 'company_id' as tenderer_raw,
    json -> 'organisations' -> tenderer.org_ref ->> 'name' as tenderer_name,
    json -> 'organisations' -> tenderer.org_ref ->> 'country' as tenderer_country,
    contract_ids,
    list_transform(contract_ids, lambda c: json -> 'contracts' -> c ->> 'reference') as contract_references,
    list_min(list_transform(contract_ids, lambda c: try_cast(json -> 'contracts' -> c ->> 'award_date' as date)))
        as winner_decision_date,
    list_min(list_transform(contract_ids, lambda c: try_cast(json -> 'contracts' -> c ->> 'signed_date' as date)))
        as contract_signed_date,
    -- A framework agreement when a contract says so (BT-768) or the lot or notice states a framework
    -- maximum (BT-709, BT-118): calls under it are not observed here.
    coalesce(list_bool_or(list_transform(contract_ids, lambda c: (json -> 'contracts' -> c ->> 'framework') = 'true')),
             false)
        or lot.framework_max_value is not null or framework_max_value is not null as is_framework_agreement,
    json -> 'organisations' -> buyer_ref ->> 'company_id' as buyer_raw,
    json -> 'organisations' -> buyer_ref ->> 'name' as buyer_name,
    notice_value,
    notice_currency,
    framework_max_value,
    framework_currency,
    rf.source_file,
    coalesce(rf.fetched_at, try_cast(json ->> 'first_observed' as timestamptz)) as ingested_at
from tenderers
left join {{ ref('stg_raw_file') }} as rf on rf.source_file = tenderers.raw_path
