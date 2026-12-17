-- Gold fact: daily crawl status per watched ATS career board, keyed by date_day and board.
-- Replaces fct_org_career_board_days with standardized column names and enforced contract.
{{ config(materialized='table') }}
select
    cast(day as date) as date_day,
    cast(board as varchar) as board,
    cast(system as varchar) as system,
    cast({{ organisation_sk('organisation_number', 'employer_as_written') }} as varchar) as organisation_sk,
    cast(organisation_number as varchar) as organisation_number,
    cast(employer_as_written as varchar) as employer_as_written,
    cast(sources as varchar[]) as sources,
    cast(status as varchar) as status,
    cast(positions as integer) as position_count,
    cast(truncated as boolean) as is_truncated,
    cast('{{ run_started_at }}' as timestamptz) as built_at
from {{ ref('int_org_career_board_days') }}
