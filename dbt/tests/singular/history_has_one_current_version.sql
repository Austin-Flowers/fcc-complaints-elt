-- Exactly one open version per complaint, and it says the same as staging.

select
    staging.complaint_id,
    count(history.complaint_id) as open_versions
from {{ ref('stg_fcc__complaints') }} as staging
left join {{ ref('complaint_history') }} as history
    on
        staging.complaint_id = history.complaint_id
        and staging.content_hash = history.content_hash
        and history.dbt_valid_to is null
group by 1
having count(history.complaint_id) != 1
