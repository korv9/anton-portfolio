-- Silver: one row per open position on an employer's own career board and day (ats.py), keyed by
-- organisation number. `counts` flags Swedish Data/IT roles; `in_sweden_active` retains all Swedish
-- roles across occupations for broader canonical coverage.
select
    day,
    board,
    {{ organisation_number('organisation_number_raw') }} as organisation_number,
    title,
    location,
    country,
    remote,
    published,
    url,
    in_sweden,
    data_it,
    requisition_id,
    description,
    text_origin,
    contact_redactions,
    department,
    employment_type,
    workplace_model,
    application_deadline,
    compensation,
    source_file,
    ingested_at,
    coalesce(in_sweden, true) as in_sweden_active,
    data_it and coalesce(in_sweden, true) as counts
from {{ ref('stg_ats_positions') }}
