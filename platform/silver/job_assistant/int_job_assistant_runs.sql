-- Silver: scheduled ads.py runs with UTC run day and normalised outcome counts.
select
    cast(timezone('UTC', started) as date) as run_day,
    started,
    finished,
    outcome,
    ads_kept,
    ads_current,
    ads_new,
    ads_changed,
    ads_removed
from {{ ref('stg_job_assistant_runs') }}
