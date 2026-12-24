-- Adds what the reference tables know: the issue group, and where the caller ID claims to be from.

with complaints as (

    select * from {{ ref('stg_fcc__complaints') }}

),

issue_taxonomy as (

    select * from {{ ref('issue_taxonomy') }}

),

area_codes as (

    select * from {{ ref('area_codes') }}

)

select
    complaints.*,
    coalesce(issue_taxonomy.issue_group, 'Not stated') as issue_group,
    coalesce(issue_taxonomy.issue_group = 'Unwanted calls', false) as is_unwanted_call,
    area_codes.state as caller_id_state
from complaints
left join issue_taxonomy
    on complaints.issue = issue_taxonomy.issue
left join area_codes
    on left(complaints.caller_id_number, 3) = cast(area_codes.area_code as varchar)
