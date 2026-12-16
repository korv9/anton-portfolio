{% test not_in_future(model, column_name) %}
-- Fails if any non-null timestamp lies in the future (allowing 5 minutes for clock skew).
select {{ column_name }}
from {{ model }}
where {{ column_name }} is not null
  and try_cast({{ column_name }} as timestamptz) > current_timestamp + interval '5 minutes'
{% endtest %}
