{#
  A model's schema is its layer, the folder its path starts with (bronze, silver, gold); seeds
  and others keep their configured schema. No <target>_<schema> prefix, so scripts address
  `gold.fct_job_ads` whatever the target is called.
#}
{% macro generate_schema_name(custom_schema_name, node) -%}
    {%- set path = node.original_file_path -%}
    {%- set layers = ['bronze', 'silver', 'gold'] | select('in', [path[:6], path[:4]]) | list -%}
    {%- if custom_schema_name -%}{{ custom_schema_name | trim }}
    {%- elif node.resource_type in ('model', 'snapshot') and layers -%}{{ layers[0] }}
    {%- else -%}{{ target.schema }}
    {%- endif -%}
{%- endmacro %}
