-- What people complain about: each issue group's share of the year, and the change on last year.

with yearly as (

    select
        cast(extract(year from filed_on) as integer) as filed_year,
        issue_group,
        count(*) as complaints
    from {{ ref('fct_complaints') }}
    group by 1, 2

),

shares as (

    select
        filed_year,
        issue_group,
        complaints,
        100.0 * complaints / sum(complaints) over (partition by filed_year) as share_pct
    from yearly

)

select
    this_year.filed_year,
    this_year.issue_group,
    this_year.complaints,
    cast(this_year.share_pct as decimal(5, 2)) as share_pct,
    -- Joined on the year rather than taken with lag(), which would compare with whatever year came
    -- before if a group had none.
    cast(this_year.share_pct - last_year.share_pct as decimal(5, 2)) as change_in_points
from shares as this_year
left join shares as last_year
    on
        this_year.issue_group = last_year.issue_group
        and this_year.filed_year = last_year.filed_year + 1
