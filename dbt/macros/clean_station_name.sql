{# The same station appears as "Morgan St & Lake St", "Morgan St & Lake St*" and "[Archived] ...". #}
{% macro clean_station_name(column) -%}
    nullif(trim(regexp_replace(regexp_replace({{ column }}, '^\s*\[Archived\]\s*', ''), '\*\s*$', '')), '')
{%- endmacro %}
