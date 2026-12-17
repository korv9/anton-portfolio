-- mart_organisation_current keeps every legal entity in dim_organisation once: its left joins never fan out.
select
    (select count(*) from {{ ref('mart_organisation_current') }}) as mart_rows,
    (select count(*) from {{ ref('dim_organisation') }} where organisation_number is not null) as dim_legal_rows
where (select count(*) from {{ ref('mart_organisation_current') }})
   <> (select count(*) from {{ ref('dim_organisation') }} where organisation_number is not null)
   or (select count(distinct organisation_number) from {{ ref('mart_organisation_current') }})
   <> (select count(*) from {{ ref('mart_organisation_current') }})
