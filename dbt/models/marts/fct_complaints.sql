{{
    config(
        materialized='incremental',
        unique_key='complaint_id',
        incremental_strategy='merge',
        on_schema_change='fail',
        post_hook="{{ apply_governance() }}"
    )
}}

select
    complaint_id,
    filed_at,
    filed_on,
    issue_occurred_on,
    service,
    service_method,
    issue,
    issue_group,
    is_unwanted_call,
    call_type,
    call_subject,
    caller_id_number,
    caller_id_state,
    city,
    state,
    zip,
    source_updated_at,
    loaded_at
from {{ ref('int_complaints_classified') }}

{% if is_incremental() %}
    -- Filter on when the FCC changed the row, not on when the complaint was filed: edits arrive up
    -- to two months after filing. The extra days pick up rows that a load brought in behind the
    -- newest change.
    where source_updated_at > (
        select max(existing.source_updated_at) - interval '{{ var("late_arriving_days") }} days'
        from {{ this }} as existing
    )
{% endif %}
