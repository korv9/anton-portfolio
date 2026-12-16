-- Gold fact: unified append-only source run log across all Bronze sources.
-- Replaces mart_job_assistant_runs_daily and int_job_assistant_runs; export.py aggregates
-- daily Platsbanken run totals for status.json.
{{ config(materialized='table') }}
select
    cast(run_id as varchar) as run_id,
    cast(github_run_id as varchar) as github_run_id,
    cast(source_id as varchar) as source,
    cast(partition_key as varchar) as partition_key,
    cast(run_day as date) as date_day,
    cast(started_at as timestamptz) as started_at,
    cast(finished_at as timestamptz) as finished_at,
    cast(outcome as varchar) as outcome,
    cast(records_fetched as integer) as records_fetched,
    cast(records_new as integer) as records_new,
    cast(records_updated as integer) as records_updated,
    cast(records_closed as integer) as records_closed,
    cast(records_unchanged as integer) as records_unchanged,
    cast(cursor_before as varchar) as cursor_before,
    cast(cursor_after as varchar) as cursor_after,
    cast(http_status as integer) as http_status,
    cast(error_code as varchar) as error_code,
    cast(error_message as varchar) as error_message,
    cast(ingested_at as timestamptz) as ingested_at,
    cast('{{ run_started_at }}' as timestamptz) as built_at
from {{ ref('int_source_runs') }}
