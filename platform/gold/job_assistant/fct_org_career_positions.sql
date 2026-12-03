-- Fact: career_positions, as silver keys it by organisation number (int_org_career_positions).
{{ config(materialized='table') }}
select * from {{ ref('int_org_career_positions') }}
