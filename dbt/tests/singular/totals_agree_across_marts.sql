-- Every aggregate must add up to the complaints it was built from.

with expected as (

    select
        count(*) as all_complaints,
        count_if(state is not null) as with_state,
        count_if(is_unwanted_call) as unwanted
    from {{ ref('fct_complaints') }}

),

actual as (

    select
        (select sum(complaints) from {{ ref('agg_issue_mix_month') }}) as all_complaints,
        (select sum(complaints) from {{ ref('agg_state_month') }}) as with_state,
        (select sum(complaints) from {{ ref('agg_unwanted_calls_month') }}) as unwanted

)

select
    expected.all_complaints,
    actual.all_complaints as in_issue_mix,
    expected.with_state,
    actual.with_state as in_state_month,
    expected.unwanted,
    actual.unwanted as in_unwanted_calls
from expected
cross join actual
where
    expected.all_complaints != actual.all_complaints
    or expected.with_state != actual.with_state
    or expected.unwanted != actual.unwanted
