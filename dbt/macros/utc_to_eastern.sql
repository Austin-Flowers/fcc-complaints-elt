{#- Convert a UTC timestamp to US Eastern wall-clock time. The two warehouses share no function
    for this. -#}
{% macro utc_to_eastern(column) -%}
    {{ return(adapter.dispatch('utc_to_eastern')(column)) }}
{%- endmacro %}

{% macro duckdb__utc_to_eastern(column) -%}
    timezone('America/New_York', timezone('UTC', {{ column }}))
{%- endmacro %}

{% macro snowflake__utc_to_eastern(column) -%}
    convert_timezone('UTC', 'America/New_York', {{ column }})
{%- endmacro %}
