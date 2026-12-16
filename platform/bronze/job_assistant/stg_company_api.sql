-- Bronze staging: Bolagsverket API company records (companies.py), one row per fetched legal entity.
-- Uses raw_or_empty so warehouse builds succeed when companies.json has not been fetched yet.
with file as (
    select
        json -> 'companies' as companies,
        coalesce(try_cast(json ->> 'fetched_at' as timestamptz), try_cast(json ->> 'updated_at' as timestamptz)) as file_ingested_at
    from {{ raw_or_empty('job_assistant_companies', 'companies_api', 'job_assistant/companies.json') }}
),
entries as (
    select e.key as number, e.value as company, file_ingested_at
    from (
        select unnest(map_entries(cast(companies as map(varchar, json)))) as e, file_ingested_at
        from file
        where companies is not null
    )
)
select
    number as organisation_number_raw,
    company ->> 'legal_name' as legal_name,
    try_cast(company ->> 'registered_date' as date) as registered_date,
    company ->> 'form' as legal_form,
    try_cast(company ->> 'active' as boolean) as active,
    coalesce(try_cast(company ->> 'insolvency_warning' as boolean), false) as insolvency_warning,
    company ->> 'deregistered_reason' as deregistered_reason,
    company ->> 'business_description' as business_description,
    company ->> 'hq_city' as hq_city,
    company -> 'sni' -> 0 ->> 'code' as sni_code,
    company -> 'sni' -> 0 ->> 'text' as sni_text,
    cast(null as varchar) as source_file,
    coalesce(try_cast(company ->> 'fetched_at' as timestamptz), file_ingested_at) as ingested_at
from entries
