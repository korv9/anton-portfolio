{# A match key for an employer or a headline: lower case, legal-form words and everything but
   letters and digits removed, so "Netlight Consulting AB" and "NETLIGHT CONSULTING" meet. #}
{% macro job_match_key(column) %}
    nullif(regexp_replace(
        regexp_replace(lower(coalesce({{ column }}, '')), '\b(ab|aktiebolag|publ|ltd|inc|gmbh|as|oy)\b', ' ', 'g'),
        '[^a-z0-9åäöéü]+', '', 'g'), '')
{% endmacro %}
