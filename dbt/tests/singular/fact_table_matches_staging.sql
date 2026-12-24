-- The incremental model must end up equal to a full rebuild. Fails for a complaint that is missing,
-- left over, or older than the version in staging.

select
    staging.complaint_id as staging_id,
    fact.complaint_id as fact_id
from {{ ref('stg_fcc__complaints') }} as staging
full outer join {{ ref('fct_complaints') }} as fact
    on staging.complaint_id = fact.complaint_id
where
    staging.complaint_id is null
    or fact.complaint_id is null
    or staging.source_updated_at != fact.source_updated_at
