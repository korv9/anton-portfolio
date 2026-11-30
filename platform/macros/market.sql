{#- JobTech market archives overlap: an ad republished across the turn of a year is in both
    archives. Each archive therefore counts only its own period (its year, or its quarter), and
    the daily stream (archive 'stream') only the months after the last archive ends. Used by
    the silver market models on rows with `month` and `archive`. -#}
{% macro market_archives_end(relation) %}
    (select max(case when archive like '%-Q%'
                     then last_day(make_date(cast(left(archive, 4) as integer),
                                             cast(right(archive, 1) as integer) * 3, 1))
                     else make_date(cast(archive as integer), 12, 31) end)
     from {{ relation }}
     where archive <> 'stream')
{% endmacro %}

{% macro market_in_own_period(relation) %}
    case when archive = 'stream'
        then month > {{ market_archives_end(relation) }}
        when archive like '%-Q%'
        then year(month) = cast(left(archive, 4) as integer)
         and quarter(month) = cast(right(archive, 1) as integer)
        else year(month) = cast(archive as integer)
    end
{% endmacro %}
