-- What people complain about: each issue group's share of the month, and the change on the same
-- month a year earlier.

with monthly as (

    select
        cast(date_trunc('month', filed_on) as date) as filed_month,
        issue_group,
        count(*) as complaints
    from {{ ref('fct_complaints') }}
    group by 1, 2

),

shares as (

    select
        filed_month,
        issue_group,
        complaints,
        100.0 * complaints / sum(complaints) over (partition by filed_month) as share_pct
    from monthly

)

select
    this_year.filed_month,
    this_year.issue_group,
    this_year.complaints,
    cast(this_year.share_pct as decimal(5, 2)) as share_pct,
    -- Joined on the date rather than taken with lag(12), which would compare with the wrong month
    -- as soon as a group has none in between.
    cast(this_year.share_pct - last_year.share_pct as decimal(5, 2)) as change_in_points
from shares as this_year
left join shares as last_year
    on
        this_year.issue_group = last_year.issue_group
        and this_year.filed_month = cast(last_year.filed_month + interval '1 year' as date)
