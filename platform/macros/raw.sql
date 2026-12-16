{# Normalize a DuckDB `filename` column to the forward-slash path relative to PORTFOLIO_RAW
   (e.g. `job_links/data_it/2026-12-16.jsonl.gz`), matching `stg_raw_file.source_file`. #}
{% macro raw_source_file(filename_col='filename') %}
    {%- set root = env_var('PORTFOLIO_RAW', '../warehouse/raw').replace('\\', '/').rstrip('/') -%}
    case
        when {{ filename_col }} is null then cast(null as varchar)
        when starts_with(replace({{ filename_col }}, chr(92), '/'), '{{ root }}/')
            then substr(replace({{ filename_col }}, chr(92), '/'), {{ root | length + 2 }})
        else regexp_replace(replace({{ filename_col }}, chr(92), '/'), '^.*/raw/', '')
    end
{% endmacro %}
