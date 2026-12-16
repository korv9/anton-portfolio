-- One row per raw file recorded across all raw/<source>/_manifest.jsonl fetch logs
-- (latest manifest entry per source_file). Never reads `body` or `headers`.
{{ config(tags=['job_assistant', 'market']) }}
{%- set root = env_var('PORTFOLIO_RAW', '../warehouse/raw').replace('\\', '/').rstrip('/') -%}
{%- set pattern = root ~ '/*/_manifest.jsonl' -%}
{%- if execute -%}
    {%- set found = run_query("select count(*) from glob('" ~ pattern ~ "')").columns[0].values()[0] -%}
{%- else -%}
    {%- set found = 1 -%}
{%- endif -%}

{%- if found %}
with raw_rows as (
    select
        regexp_extract(replace(filename, chr(92), '/'), '([^/]+)/_manifest\.jsonl$', 1) as source,
        replace(path, chr(92), '/') as rel_path,
        url,
        sha256,
        bytes,
        try_cast(fetched_at as timestamptz) as fetched_at,
        try_cast(content_changed_at as timestamptz) as content_changed_at,
        try_cast(source_modified_at as timestamptz) as source_modified_at,
        run_id
    from read_ndjson(
        '{{ pattern }}',
        columns = {
            path: 'VARCHAR',
            url: 'VARCHAR',
            sha256: 'VARCHAR',
            bytes: 'BIGINT',
            fetched_at: 'VARCHAR',
            content_changed_at: 'VARCHAR',
            source_modified_at: 'VARCHAR',
            run_id: 'VARCHAR'
        },
        filename = true
    )
    where path is not null and length(trim(path)) > 0
)
select
    source,
    source || '/' || rel_path as source_file,
    url,
    sha256,
    bytes,
    fetched_at,
    content_changed_at,
    source_modified_at,
    run_id
from raw_rows
where source is not null and length(trim(source)) > 0
qualify row_number() over (
    partition by source || '/' || rel_path
    order by fetched_at desc nulls last, content_changed_at desc nulls last
) = 1
{%- else %}
select
    cast(null as varchar) as source,
    cast(null as varchar) as source_file,
    cast(null as varchar) as url,
    cast(null as varchar) as sha256,
    cast(null as bigint) as bytes,
    cast(null as timestamptz) as fetched_at,
    cast(null as timestamptz) as content_changed_at,
    cast(null as timestamptz) as source_modified_at,
    cast(null as varchar) as run_id
where false
{%- endif %}
