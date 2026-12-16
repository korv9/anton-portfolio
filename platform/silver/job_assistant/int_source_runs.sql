-- Silver: unified append-only source run log across all Bronze sources (stg_source_runs).
-- Historical ads.py runs from runs.jsonl were migrated into _state/source_runs.jsonl in Phase 4B.
{{ config(materialized='table') }}
select
    run_id,
    github_run_id,
    source_id,
    partition_key,
    cast(timezone('UTC', started_at) as date) as run_day,
    started_at,
    finished_at,
    outcome,
    records_fetched,
    records_new,
    records_updated,
    records_closed,
    records_unchanged,
    cursor_before,
    cursor_after,
    http_status,
    error_code,
    error_message,
    ingested_at
from {{ ref('stg_source_runs') }}
where run_id is not null and started_at is not null
qualify row_number() over (partition by run_id order by finished_at desc nulls last, started_at desc) = 1
