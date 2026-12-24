-- Unwanted calls by month and kind, and how often the caller ID showed the consumer's own state.
--
-- An in-state number is a sign of spoofing, not proof: some callers really are local, and people
-- keep their number when they move. The trend says more than the level.

with monthly as (

    select
        cast(date_trunc('month', filed_on) as date) as filed_month,
        coalesce(call_type, 'Not stated') as call_type,
        count(*) as complaints,
        cast(count_if(caller_id_state is not null and state is not null) as bigint)
            as with_both_states,
        cast(count_if(caller_id_state = state) as bigint) as from_own_state
    from {{ ref('fct_complaints') }}
    where is_unwanted_call
    group by 1, 2

)

select
    filed_month,
    call_type,
    complaints,
    with_both_states,
    from_own_state,
    cast(100.0 * from_own_state / nullif(with_both_states, 0) as decimal(5, 2))
        as from_own_state_pct
from monthly
