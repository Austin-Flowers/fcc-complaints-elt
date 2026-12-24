-- Weeks in which a state filed far more complaints than its own recent past suggests.
--
--   expected  median of the state's previous 26 weeks
--   spread    1.4826 x median absolute deviation of those weeks, and never less than the square
--             root of the expected count, the noise random arrivals alone would cause
--   score     (complaints - expected) / spread
--   anomaly   score of 5 or more, and at least 30 complaints above the expected number
--
-- Medians, because one spike would drag a mean and a standard deviation up and hide the next spike.

with weekly as (

    select
        state,
        cast(date_trunc('week', filed_on) as date) as week_start,
        count(*) as complaints
    from {{ ref('fct_complaints') }}
    where state is not null
    group by 1, 2

),

-- The first and the last week in the data are only partly covered.
complete_weeks as (

    select distinct week_start
    from weekly
    where
        week_start > (select min(oldest.week_start) from weekly as oldest)
        and week_start < (select max(newest.week_start) from weekly as newest)

),

-- A state without complaints in a week has no row above, but it is a zero, not a gap.
state_weeks as (

    select
        states.state,
        complete_weeks.week_start,
        coalesce(weekly.complaints, 0) as complaints
    from {{ ref('states') }} as states
    cross join complete_weeks
    left join weekly
        on
            states.state = weekly.state
            and complete_weeks.week_start = weekly.week_start

),

-- A self-join instead of a window: Snowflake's median() accepts no window frame.
history as (

    select
        this_week.state,
        this_week.week_start,
        this_week.complaints,
        earlier.complaints as earlier_complaints
    from state_weeks as this_week
    inner join state_weeks as earlier
        on
            this_week.state = earlier.state
            and this_week.week_start > earlier.week_start
            and this_week.week_start - interval '26 weeks' <= earlier.week_start

),

expected as (

    select
        state,
        week_start,
        complaints,
        median(earlier_complaints) as expected_complaints
    from history
    group by 1, 2, 3
    having count(*) = 26

),

spread as (

    select
        expected.state,
        expected.week_start,
        expected.complaints,
        expected.expected_complaints,
        greatest(
            1.4826 * median(abs(history.earlier_complaints - expected.expected_complaints)),
            sqrt(expected.expected_complaints),
            1
        ) as spread
    from expected
    inner join history
        on
            expected.state = history.state
            and expected.week_start = history.week_start
    group by 1, 2, 3, 4

)

select
    state,
    week_start,
    complaints,
    cast(expected_complaints as decimal(12, 1)) as expected_complaints,
    cast(spread as decimal(12, 2)) as spread,
    cast((complaints - expected_complaints) / spread as decimal(12, 2)) as score,
    (complaints - expected_complaints) / spread >= 5
    and complaints - expected_complaints >= 30 as is_anomaly
from spread
