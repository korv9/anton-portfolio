-- Fact: year_ads, as silver keys it by organisation number (int_org_year_ads).
{{ config(materialized='table') }}
select * from {{ ref('int_org_year_ads') }}
