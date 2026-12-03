-- One row per employer in SCB's register (register.py): legal form, whether active, the main SNI
-- code and its section, by organisation number.
with file as (
    select json -> 'companies' as companies
    from {{ raw_or_empty('job_assistant_companies', 'register', 'job_assistant/register.json') }}
),
numbers as (
    select companies, unnest(json_keys(companies)) as number from file
)
select
    number as organisation_number_raw,
    companies -> number ->> 'jurform' as legal_form,
    try_cast(companies -> number ->> 'active' as boolean) as active,
    companies -> number -> 'sni' -> 0 ->> 'code' as sni_code,
    companies -> number -> 'sni' -> 0 ->> 'text' as sni_text,
    companies -> number -> 'section' ->> 'code' as section_code,
    companies -> number -> 'section' ->> 'text' as section_text
from numbers
