-- mart_organisation_current keeps every dim_organisation row once: its left joins never fan out.
select (select count(*) from {{ ref('mart_organisation_current') }}) as mart_rows,
       (select count(*) from {{ ref('dim_organisation') }}) as dim_rows
where (select count(*) from {{ ref('mart_organisation_current') }})
   <> (select count(*) from {{ ref('dim_organisation') }})
   or (select count(distinct organisation_number) from {{ ref('mart_organisation_current') }})
   <> (select count(*) from {{ ref('mart_organisation_current') }})
