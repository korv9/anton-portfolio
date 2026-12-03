{# The employer star (docs/products/jobs/job-assistant.md, "Employer star"): an organisation number
   is the key of every employer fact. #}

{# The digits of an organisation number as TED, SCB or JobTech write it: a hyphen, SCB's prefix 16
   and a Swedish VAT number SE<number>01 are taken off. #}
{% macro org_digits(expression) %}
    case
        when upper(trim({{ expression }})) like 'SE%'
             and length(regexp_replace({{ expression }}, '[^0-9]', '', 'g')) = 12
             and regexp_replace({{ expression }}, '[^0-9]', '', 'g') like '%01'
            then left(regexp_replace({{ expression }}, '[^0-9]', '', 'g'), 10)
        when length(regexp_replace({{ expression }}, '[^0-9]', '', 'g')) = 12
             and regexp_replace({{ expression }}, '[^0-9]', '', 'g') like '16%'
            then right(regexp_replace({{ expression }}, '[^0-9]', '', 'g'), 10)
        else regexp_replace({{ expression }}, '[^0-9]', '', 'g')
    end
{% endmacro %}

{# A legal entity's organisation number (ten digits, first and group digit 2 or more, Luhn check),
   else null: a person's number is never a key. The rule of bronze/job_assistant/history.py legal().
   The digits are bound by a lambda over a one-element list, not a scalar subquery: DuckDB 2.0
   decorrelates a subquery per row into a plan that ran 13,000 rows out of 12 GB of memory. #}
{% macro organisation_number(expression) %}
    list_transform([{{ org_digits(expression) }}], lambda n: case
        when regexp_full_match(n, '[2-9][0-9][2-9][0-9]{7}')
             and list_sum(list_transform(range(10), lambda i:
                    (cast(substr(n, i + 1, 1) as integer) * (2 - i % 2)) // 10
                    + (cast(substr(n, i + 1, 1) as integer) * (2 - i % 2)) % 10)) % 10 = 0
            then n
     end)[1]
{% endmacro %}

{# The raw files a source reads, or no rows when none exist yet: an optional source that has
   never answered leaves its models empty instead of failing the build. #}
{% macro raw_or_empty(source_name, table_name, pattern) %}
    {%- set root = env_var('PORTFOLIO_RAW', '../warehouse/raw') -%}
    {%- if execute -%}
        {%- set found = run_query("select count(*) from glob('" ~ root ~ "/" ~ pattern ~ "')").columns[0].values()[0] -%}
    {%- else -%}
        {%- set found = 1 -%}
    {%- endif -%}
    {%- if found -%}
        {{ source(source_name, table_name) }}
    {%- else -%}
        (select cast(null as json) as json, cast(null as varchar) as filename where false)
    {%- endif -%}
{% endmacro %}
