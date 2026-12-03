-- Fact: ted_awards, as silver keys it by organisation number (int_org_ted_awards).
{{ config(materialized='table') }}
select * from {{ ref('int_org_ted_awards') }}
