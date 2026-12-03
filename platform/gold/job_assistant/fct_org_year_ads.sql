-- Fact: Data/IT ads per employer and publication year from JobTech's archives (history.py counts),
-- from 2021, for the years before the window's ad rows.
{{ config(materialized='table') }}
with counted as (
    select {{ organisation_number('organisation_number_raw') }} as organisation_number, cast(year as integer) as year, ads
    from {{ ref('stg_job_assistant_employer_years') }}
)
select organisation_number, year, sum(ads) as ads
from counted
where organisation_number is not null
group by all
