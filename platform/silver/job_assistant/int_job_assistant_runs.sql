-- Silver: scheduled jobtech_jobstream runs derived from unified int_source_runs for
-- mart_job_assistant_runs_daily and status.json backwards compatibility.
select
    run_day,
    started_at as started,
    finished_at as finished,
    case when outcome = 'succeeded' then 'ok' else outcome end as outcome,
    cast(null as integer) as ads_kept,
    cast(null as integer) as ads_current,
    records_new as ads_new,
    records_updated as ads_changed,
    records_closed as ads_removed
from {{ ref('int_source_runs') }}
where source_id = 'jobtech_jobstream'
