-- Every eForms award (fct_org_ted_awards, result_source eforms) is one notice and organisation among
-- the winning award lines, and every such pair has its award: the aggregation neither drops nor
-- invents a winner.
with lines as (
    select distinct publication_number, organisation_number
    from {{ ref('fct_ted_award_lines') }}
    where lot_status = 'selec-w' and tender_id is not null and organisation_number is not null
),
awards as (
    select publication_number, organisation_number
    from {{ ref('fct_org_ted_awards') }}
    where result_source = 'eforms'
)
(select *, 'award without a line' as problem from awards except select *, 'award without a line' from lines)
union all
(select *, 'line without an award' as problem from lines except select *, 'line without an award' from awards)
