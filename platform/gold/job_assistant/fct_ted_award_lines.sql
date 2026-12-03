-- Fact: one row per TED contract award notice, lot result, winning tender and organisation in the
-- tendering party, from the notice's eForms results (int_ted_award_lines); a lot without a winner
-- keeps one row with no tender (lot_status clos-nw or open-nw).
{{ config(materialized='table') }}
select * from {{ ref('int_ted_award_lines') }}
