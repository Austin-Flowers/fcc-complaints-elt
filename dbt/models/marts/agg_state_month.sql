-- Complaints per 100,000 residents, by state and month.

with monthly as (

    select
        state,
        cast(date_trunc('month', filed_on) as date) as filed_month,
        count(*) as complaints,
        cast(count_if(is_unwanted_call) as bigint) as unwanted_call_complaints
    from {{ ref('fct_complaints') }}
    where state is not null
    group by 1, 2

),

-- Some people file hundreds of complaints. A high share here warns that a state's rate says more
-- about a few of them than about the state.
by_zip as (

    select
        state,
        cast(date_trunc('month', filed_on) as date) as filed_month,
        zip,
        count(*) as complaints
    from {{ ref('fct_complaints') }}
    where state is not null and zip is not null
    group by 1, 2, 3

),

busiest_zip as (

    select
        state,
        filed_month,
        max(complaints) as complaints
    from by_zip
    group by 1, 2

),

latest_population as (

    select max(year) as newest_year from {{ ref('state_population') }}

)

select
    monthly.state,
    states.state_name,
    states.census_region,
    monthly.filed_month,
    monthly.complaints,
    monthly.unwanted_call_complaints,
    state_population.population,
    state_population.year as population_year,
    cast(
        100000.0 * monthly.complaints / state_population.population as decimal(12, 2)
    ) as complaints_per_100k,
    cast(
        100000.0 * monthly.unwanted_call_complaints / state_population.population as decimal(12, 2)
    ) as unwanted_calls_per_100k,
    cast(100.0 * busiest_zip.complaints / monthly.complaints as decimal(5, 2)) as busiest_zip_pct,
    -- The first month starts on 31 October 2014 and the last one is still running.
    monthly.filed_month > date '2014-10-01'
    and monthly.filed_month < (select max(newest.filed_month) from monthly as newest)
        as is_complete_month
from monthly
inner join {{ ref('states') }} as states
    on monthly.state = states.state
left join busiest_zip
    on
        monthly.state = busiest_zip.state
        and monthly.filed_month = busiest_zip.filed_month
cross join latest_population
-- Left join: Guam, the Virgin Islands, American Samoa and the Northern Marianas have no estimate in
-- the Census file, so they keep their counts and get no rate. Years after the newest estimate use
-- the newest estimate.
left join {{ ref('state_population') }} as state_population
    on
        monthly.state = state_population.state
        and state_population.year = least(
            cast(extract(year from monthly.filed_month) as integer), latest_population.newest_year
        )
