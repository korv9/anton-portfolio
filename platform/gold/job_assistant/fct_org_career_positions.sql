-- Fact: one row per open position on an employer's own career board and day (ats.py), keyed by
-- organisation number. data_it and in_sweden say whether it counts as a Swedish Data/IT role.
{{ config(materialized='table') }}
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
    data_it and coalesce(in_sweden, true) as counts
from {{ ref('stg_ats_positions') }}
