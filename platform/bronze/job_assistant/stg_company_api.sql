-- Bronze staging: Bolagsverket API company records (companies.py), one row per fetched legal entity.
-- Uses raw_or_empty so warehouse builds succeed when companies.json has not been fetched yet.
with raw as (
    select *
    from {{ raw_or_empty('job_assistant_companies', 'companies_api', 'job_assistant/companies.json') }}
),
entries as (
    select unnest(map_entries(from_json(json -> 'companies', 'MAP(VARCHAR, JSON)'))) as entry
    from raw
    where json -> 'companies' is not null
)
select
    entry.key as organisation_number_raw,
    entry.value ->> 'legal_name' as legal_name,
    try_cast(entry.value ->> 'registered_date' as date) as registered_date,
    entry.value ->> 'form' as legal_form,
    try_cast(entry.value ->> 'active' as boolean) as active,
    coalesce(try_cast(entry.value ->> 'insolvency_warning' as boolean), false) as insolvency_warning,
    entry.value ->> 'deregistered_reason' as deregistered_reason,
    entry.value ->> 'business_description' as business_description,
    entry.value ->> 'hq_city' as hq_city,
    entry.value -> 'sni' -> 0 ->> 'code' as sni_code,
    entry.value -> 'sni' -> 0 ->> 'text' as sni_text
from entries
