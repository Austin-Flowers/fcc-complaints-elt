{#- Use the schema names from snowflake/01_roles_and_warehouses.sql as they are. dbt's default would
    prefix them with the target schema ("marts_staging"), and the grants would point at nothing. -#}
{% macro generate_schema_name(custom_schema_name, node) -%}
    {{ (custom_schema_name or target.schema) | trim }}
{%- endmacro %}
