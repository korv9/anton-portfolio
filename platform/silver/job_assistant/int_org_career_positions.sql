-- Silver: one row per open position on an employer's own career board and day (ats.py), keyed by
-- resolved organisation number. Board-level overrides in int_org_career_board_days take precedence
-- over raw position-level organisation_number_raw so rejected/foreign/group boards are never leaked.
with board_day_org as (
    select
        day,
        board,
        organisation_number as resolved_org_number
    from {{ ref('int_org_career_board_days') }}
)
select
    p.day,
    p.board,
    case
        when b.board is not null then b.resolved_org_number
        else {{ organisation_number('p.organisation_number_raw') }}
    end as organisation_number,
    p.title,
    p.location,
    p.country,
    p.remote,
    p.published,
    p.url,
    p.in_sweden,
    p.data_it,
    p.requisition_id,
    p.description,
    p.text_origin,
    p.contact_redactions,
    p.department,
    p.employment_type,
    p.workplace_model,
    p.application_deadline,
    p.compensation,
    p.source_file,
    p.ingested_at,
    coalesce(p.in_sweden, true) as in_sweden_active,
    p.data_it and coalesce(p.in_sweden, true) as counts
from {{ ref('stg_ats_positions') }} as p
left join board_day_org as b on b.board = p.board and b.day = p.day
