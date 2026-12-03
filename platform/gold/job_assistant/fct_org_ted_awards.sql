-- Fact: one row per TED contract award notice and winning employer, keyed by the winner's
-- organisation number (a foreign or personal identifier is left out) and the award day.
{{ config(materialized='table') }}
with awards as (
    select
        *,
        {{ organisation_number('winner_raw') }} as organisation_number,
        {{ organisation_number('buyer_raw') }} as buyer_organisation_number
    from {{ ref('stg_ted_awards') }}
)
select
    publication_number,
    organisation_number,
    award_date,
    winners_on_notice,
    winner_name,
    buyer_organisation_number,
    buyer_name,
    cpv_codes,
    notice_value,
    currency
from awards
where organisation_number is not null
qualify row_number() over (partition by publication_number, organisation_number order by award_date) = 1
