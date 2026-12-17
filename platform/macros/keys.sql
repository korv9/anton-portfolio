{# NULL-safe deterministic surrogate keys and canonical external ID helpers. #}

{% macro safe_key_part(col) -%}
coalesce(nullif(trim(cast({{ col }} as varchar)), ''), '__missing__')
{%- endmacro %}

{% macro surrogate_key(cols) -%}
md5({% for c in cols %}{{ safe_key_part(c) }}{% if not loop.last %} || '|' || {% endif %}{% endfor %})
{%- endmacro %}

{% macro job_ad_sk(source_col, external_job_id_col) -%}
{{ surrogate_key([source_col, external_job_id_col]) }}
{%- endmacro %}

{% macro location_sk(country_col, municipality_col, region_col) -%}
{{ surrogate_key([country_col, municipality_col, region_col]) }}
{%- endmacro %}

{% macro organisation_sk(org_num_col, employer_col) -%}
md5(
    case
        when nullif(trim(cast({{ org_num_col }} as varchar)), '') is not null
            then 'org:' || trim(cast({{ org_num_col }} as varchar))
        when nullif({{ job_match_key(employer_col) }}, '') is not null
            then 'name:' || {{ job_match_key(employer_col) }}
        else 'unknown'
    end
)
{%- endmacro %}

{% macro safe_external_id(prefix_sql, raw_id_col) -%}
case
    when regexp_full_match({{ prefix_sql }} || cast({{ raw_id_col }} as varchar), '^[0-9A-Za-z_-]{1,80}$')
        then {{ prefix_sql }} || cast({{ raw_id_col }} as varchar)
    else {{ prefix_sql }} || left(sha256(cast({{ raw_id_col }} as varchar)), 16)
end
{%- endmacro %}
