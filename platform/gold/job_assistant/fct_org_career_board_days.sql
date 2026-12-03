-- Fact: career_board_days, as silver keys it by organisation number (int_org_career_board_days).
{{ config(materialized='table') }}
select * from {{ ref('int_org_career_board_days') }}
