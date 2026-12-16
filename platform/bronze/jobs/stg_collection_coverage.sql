select publication_month, source_uri, source_sha256, source_rows, candidate_rows,
    completed_at, status, scope_version,
    cast(null as varchar) as source_file,
    try_cast(completed_at as timestamptz) as ingested_at
from {{ source('jobtech', 'collection_coverage') }}
