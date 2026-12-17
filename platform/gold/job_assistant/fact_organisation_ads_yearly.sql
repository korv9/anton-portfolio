-- Gold fact: archived Data/IT ad counts per legal entity and publication year (from 2021).
-- Replaces fct_org_year_ads with standardized column names and enforced contract.
{{ config(materialized='table') }}
select
    cast({{ organisation_sk('organisation_number', 'cast(null as varchar)') }} as varchar) as organisation_sk,
    cast(organisation_number as varchar) as organisation_number,
    cast(year as integer) as year,
    cast(ads as bigint) as ad_count,
    cast('{{ run_started_at }}' as timestamptz) as built_at
from {{ ref('int_org_year_ads') }}
