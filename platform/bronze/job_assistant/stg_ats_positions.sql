-- One row per open position on a career board and day (ats.py), including PII-redacted text and metadata.
select
    cast(json ->> 'day' as date) as day,
    json ->> 'board' as board,
    json ->> 'organisation_number' as organisation_number_raw,
    json ->> 'title' as title,
    json ->> 'location' as location,
    json ->> 'country' as country,
    try_cast(json ->> 'remote' as boolean) as remote,
    try_cast(json ->> 'published' as date) as published,
    json ->> 'url' as url,
    try_cast(json ->> 'sweden' as boolean) as in_sweden,
    try_cast(json ->> 'data_it' as boolean) as data_it,
    json ->> 'requisition_id' as requisition_id,
    json ->> 'description' as description,
    json ->> 'text_origin' as text_origin,
    coalesce(try_cast(json ->> 'contact_redactions' as integer), 0) as contact_redactions,
    json ->> 'department' as department,
    json ->> 'employment_type' as employment_type,
    json ->> 'workplace_model' as workplace_model,
    try_cast(json ->> 'application_deadline' as date) as application_deadline,
    json ->> 'compensation' as compensation,
    coalesce(try_cast(json ->> 'carried_forward' as boolean), false) as carried_forward,
    cast(null as varchar) as source_file,
    cast(null as timestamptz) as ingested_at
from {{ raw_or_empty('job_ats', 'positions', 'job_ats/positions/*.jsonl.gz') }}
-- A stopped upload can leave one half of a day. An empty positions file is valid.
where parse_filename(filename) in (
    select parse_filename(file)
    from glob('{{ env_var("PORTFOLIO_RAW", "../warehouse/raw") }}/job_ats/boards/*.jsonl.gz')
)
