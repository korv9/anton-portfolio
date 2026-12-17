-- One row per employer in SCB's register (register.py): the registered name (legal_name, as SCB writes
-- it, often in capitals) and trade name, legal form, whether active, the main SNI code and its section.
-- A map's entries give one object per key. Unnesting json_keys beside the whole file, or json_each
-- (which returns the root document on every row), carried the file on every row and ran the
-- refresh out of memory.
with file as (
    select
        json -> 'companies' as companies,
        try_cast(json ->> 'fetched_at' as timestamptz) as ingested_at
    from {{ raw_or_empty('job_assistant_companies', 'register', 'job_assistant/register.json') }}
),
numbers as (
    select e.key as number, e.value as company, ingested_at
    from (select unnest(map_entries(cast(companies as map(varchar, json)))) as e, ingested_at from file)
)
select
    number as organisation_number_raw,
    company ->> 'name' as legal_name,
    company ->> 'trade_name' as trade_name,
    company ->> 'jurform' as legal_form,
    try_cast(company ->> 'active' as boolean) as active,
    company -> 'sni' -> 0 ->> 'code' as sni_code,
    company -> 'sni' -> 0 ->> 'text' as sni_text,
    company -> 'section' ->> 'code' as section_code,
    company -> 'section' ->> 'text' as section_text,
    cast(null as varchar) as source_file,
    ingested_at
from numbers
