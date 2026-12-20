-- Sprint 3.5 DQ Contract: verify mart_employer_intelligence maintains exact 1:1 grain with
-- verified legal entities in dim_organisation and never invents invalid junior/TED ratios.
with counts as (
    select
        (select count(*) from {{ ref('mart_employer_intelligence') }}) as mart_rows,
        (select count(*) from {{ ref('dim_organisation') }} where not is_unknown and organisation_number is not null) as dim_rows
)
select 'grain_mismatch' as issue, mart_rows, dim_rows
from counts
where mart_rows <> dim_rows
union all
select 'invalid_junior_share' as issue, count(*) as mart_rows, 0 as dim_rows
from {{ ref('mart_employer_intelligence') }}
where junior_share_12m is not null and (junior_share_12m < 0 or junior_share_12m > 1 or ads_12m < 3)
having count(*) > 0
union all
select 'negative_ted_sek' as issue, count(*) as mart_rows, 0 as dim_rows
from {{ ref('mart_employer_intelligence') }}
where ted_single_winner_sek_total is not null and ted_single_winner_sek_total < 0
having count(*) > 0
