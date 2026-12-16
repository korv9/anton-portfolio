-- One row per Bronze source run recorded in warehouse/raw/_state/source_runs.jsonl.
select
    json ->> 'run_id' as run_id,
    json ->> 'github_run_id' as github_run_id,
    json ->> 'source_id' as source_id,
    coalesce(json ->> 'partition_key', 'default') as partition_key,
    try_cast(json ->> 'started_at' as timestamptz) as started_at,
    try_cast(json ->> 'finished_at' as timestamptz) as finished_at,
    json ->> 'outcome' as outcome,
    coalesce(try_cast(json ->> 'records_fetched' as integer), 0) as records_fetched,
    coalesce(try_cast(json ->> 'records_new' as integer), 0) as records_new,
    coalesce(try_cast(json ->> 'records_updated' as integer), 0) as records_updated,
    coalesce(try_cast(json ->> 'records_closed' as integer), 0) as records_closed,
    coalesce(try_cast(json ->> 'records_unchanged' as integer), 0) as records_unchanged,
    json ->> 'cursor_before' as cursor_before,
    json ->> 'cursor_after' as cursor_after,
    try_cast(json ->> 'http_status' as integer) as http_status,
    json ->> 'error_code' as error_code,
    json ->> 'error_message' as error_message,
    cast(null as varchar) as source_file,
    coalesce(try_cast(json ->> 'finished_at' as timestamptz), try_cast(json ->> 'started_at' as timestamptz)) as ingested_at
from {{ raw_or_empty('job_assistant_state', 'source_runs', '_state/source_runs.jsonl') }}
