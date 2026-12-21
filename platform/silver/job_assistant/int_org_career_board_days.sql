-- Silver: one row per career board and day it was read, with deterministic, precision-first
-- organisation_number resolution (overrides -> observed org.nr -> unique normalized legal name).
with raw_boards as (
    select
        day,
        board,
        system,
        {{ organisation_number('organisation_number_raw') }} as raw_org_number,
        employer as employer_as_written,
        sources,
        status,
        positions,
        truncated
    from {{ ref('stg_ats_boards') }}
),
overrides as (
    select
        board_key,
        override_type,
        {{ organisation_number('organisation_number') }} as override_org_number
    from {{ ref('employer_overrides') }}
),
-- Latest authoritative org.nr ever observed for the same board across days
board_known_org as (
    select
        board,
        arg_max(raw_org_number, day) as known_org_number
    from raw_boards
    where raw_org_number is not null
    group by 1
),
-- Strictly unique non-intermediary legal/trade match keys from SCB/companies (zero ambiguity!)
company_names as (
    select organisation_number, legal_name as company_name
    from {{ ref('int_org_companies') }}
    where organisation_number is not null
      and legal_name is not null
      and not coalesce(intermediary, false)
    union all
    select organisation_number, trade_name as company_name
    from {{ ref('int_org_companies') }}
    where organisation_number is not null
      and trade_name is not null
      and not coalesce(intermediary, false)
),
unique_company_key as (
    select
        {{ job_match_key('company_name') }} as match_key,
        min(organisation_number) as resolved_org_number
    from company_names
    where length({{ job_match_key('company_name') }}) >= 4
    group by 1
    having count(distinct organisation_number) = 1
),
blocked_hosts as (
    select lower(trim(host)) as host
    from {{ ref('non_company_hosts') }}
    where host is not null and trim(host) <> ''
),
unique_company_domain as (
    select
        lower(trim(domain)) as domain,
        min(organisation_number) as resolved_org_number
    from {{ ref('int_org_companies') }}
    where organisation_number is not null
      and domain is not null
      and trim(domain) <> ''
      and not coalesce(intermediary, false)
      and lower(trim(domain)) not in (select host from blocked_hosts)
    group by 1
    having count(distinct organisation_number) = 1
)
select
    b.day,
    b.board,
    b.system,
    case
        when ov.override_type = 'confirm_org' and ov.override_org_number is not null then ov.override_org_number
        when ov.override_type in ('mark_foreign', 'mark_corporate_group', 'mark_intermediary') then null
        when ov.override_type = 'reject_match' and (ov.override_org_number is null or coalesce(b.raw_org_number, bk.known_org_number, uk.resolved_org_number, ud.resolved_org_number) = ov.override_org_number) then null
        else coalesce(b.raw_org_number, bk.known_org_number, uk.resolved_org_number, ud.resolved_org_number)
    end as organisation_number,
    b.employer_as_written,
    b.sources,
    b.status,
    b.positions,
    b.truncated
from raw_boards as b
left join overrides as ov on ov.board_key = b.board
left join board_known_org as bk on bk.board = b.board
left join unique_company_key as uk
    on b.raw_org_number is null
   and bk.known_org_number is null
   and b.employer_as_written is not null
   and uk.match_key = {{ job_match_key('b.employer_as_written') }}
left join unique_company_domain as ud
    on b.raw_org_number is null
   and bk.known_org_number is null
   and uk.resolved_org_number is null
   and b.system in ('teamtailor_custom', 'custom_html')
   and ud.domain = lower(split_part(b.board, '/', 2))
