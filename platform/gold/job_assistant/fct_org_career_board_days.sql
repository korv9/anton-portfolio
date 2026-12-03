-- Fact: one row per career board and day it was read, with whether it answered; an employer whose
-- boards all answered on a day has a known count of open positions that day, even zero.
{{ config(materialized='table') }}
select
    day,
    board,
    system,
    {{ organisation_number('organisation_number_raw') }} as organisation_number,
    employer as employer_as_written,
    sources,
    status,
    positions,
    truncated
from {{ ref('stg_ats_boards') }}
