-- One record per JobTech archive counted.
select
    m.*,
    cast(null as varchar) as source_file,
    try_cast(m.counted_at as timestamptz) as ingested_at
from {{ source('jobtech_market', 'manifests') }} as m
