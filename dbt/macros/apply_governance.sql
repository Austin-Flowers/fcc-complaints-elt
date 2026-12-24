{#- Attach the policies from snowflake/04_governance.sql to a table dbt has just built. DuckDB has
    no policies, so there this does nothing. -#}
{% macro apply_governance() -%}
    {%- if target.type == 'snowflake' and var('apply_governance') -%}
        alter table {{ this }}
            modify column zip set masking policy governance.mask_zip force;
        alter table {{ this }} drop all row access policies;
        alter table {{ this }} add row access policy governance.states_by_role on (state);
    {%- endif -%}
{%- endmacro %}
