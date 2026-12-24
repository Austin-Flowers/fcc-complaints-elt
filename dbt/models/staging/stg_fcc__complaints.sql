-- One row per complaint, latest version, with types fixed and the source's three spellings of
-- "nothing" (NULL, '' and 'None') turned into NULL.

with source as (

    select * from {{ source('fcc', 'complaints') }}

),

cleaned as (

    select
        ticket_id as complaint_id,
        try_cast(ticket_created as timestamp) as filed_at,
        cast(try_cast(issue_date as timestamp) as date) as stated_issue_date,
        nullif(trim(issue_type), '') as service,
        nullif(trim(method), '') as service_method,
        nullif(trim(issue), '') as issue,
        nullif(trim(type_of_call_or_messge), '') as call_type,
        nullif(nullif(trim(type_of_property_goods_or_services), ''), 'None') as call_subject,
        nullif(nullif(trim(caller_id_number), ''), 'None') as caller_id_number,
        nullif(nullif(trim(city), ''), 'None') as city,
        nullif(nullif(upper(trim(state)), ''), 'NONE') as state,
        nullif(nullif(nullif(trim(zip), ''), 'None'), '00000') as zip,
        try_cast(latitude as double) as zip_latitude,
        try_cast(longitude as double) as zip_longitude,
        _source_created_at as published_at,
        _source_updated_at as source_updated_at,
        _loaded_at as loaded_at
    from source

)

select
    complaint_id,
    filed_at,
    cast({{ utc_to_eastern('filed_at') }} as date) as filed_on,
    -- Consumers type this date by hand, with years from 0001 to 9999. Keep it only if it can be
    -- true: not after the filing (one day of slack for time zones), at most ten years before it.
    case
        when
            stated_issue_date <= cast(filed_at as date) + interval '1 day'
            and stated_issue_date >= cast(filed_at as date) - interval '10 years'
            then stated_issue_date
    end as issue_occurred_on,
    service,
    service_method,
    issue,
    call_type,
    call_subject,
    caller_id_number,
    city,
    state,
    zip,
    zip_latitude,
    zip_longitude,
    published_at,
    source_updated_at,
    loaded_at,
    -- Changes when the complaint itself changes, and not when the FCC only touches the row.
    md5(
        concat_ws(
            '|',
            coalesce(service, ''),
            coalesce(service_method, ''),
            coalesce(issue, ''),
            coalesce(call_type, ''),
            coalesce(call_subject, ''),
            coalesce(caller_id_number, ''),
            coalesce(city, ''),
            coalesce(state, ''),
            coalesce(zip, ''),
            coalesce(cast(stated_issue_date as varchar), '')
        )
    ) as content_hash
from cleaned
