-- One row per career board and day ats.py read it: its tie to an organisation number, the sources
-- that named it, whether it answered and how many positions it held.
select
    cast(json ->> 'day' as date) as day,
    json ->> 'board' as board,
    json ->> 'system' as system,
    json ->> 'organisation_number' as organisation_number_raw,
    json ->> 'employer' as employer,
    coalesce(from_json(json -> 'sources', '["VARCHAR"]'), []) as sources,
    json ->> 'status' as status,
    try_cast(json ->> 'positions' as integer) as positions,
    try_cast(json ->> 'truncated' as boolean) as truncated,
    cast(null as varchar) as source_file,
    cast(null as timestamptz) as ingested_at
from {{ raw_or_empty('job_ats', 'boards', 'job_ats/boards/*.jsonl.gz') }}
-- A stopped upload can leave one half of a day. An empty positions file is valid.
where parse_filename(filename) in (
    select parse_filename(file)
    from glob('{{ env_var("PORTFOLIO_RAW", "../warehouse/raw") }}/job_ats/positions/*.jsonl.gz')
)
