-- A stream and a task that keep every edit the merge makes to raw.complaints.
--
-- The dbt snapshot sees the table once per dbt run, so two edits between runs look like one. The
-- stream sees each merge. The task costs nothing while the stream is empty: its WHEN condition is
-- checked in the cloud services layer, without starting a warehouse.

use role accountadmin;
use schema fcc.raw;

create table if not exists complaint_changes (
    ticket_id bigint not null,
    change varchar not null,
    issue_type varchar,
    method varchar,
    issue varchar,
    city varchar,
    state varchar,
    zip varchar,
    _source_updated_at timestamp_ntz not null,
    _load_id varchar not null,
    recorded_at timestamp_ntz not null
);

create stream if not exists complaints_stream on table complaints;

create task if not exists record_complaint_changes
    warehouse = fcc_load_wh
    schedule = '60 minutes'
when system$stream_has_data('FCC.RAW.COMPLAINTS_STREAM')
as
    insert into fcc.raw.complaint_changes
    select
        ticket_id,
        -- An update appears in a stream as a DELETE of the old row and an INSERT of the new one.
        iff(metadata$action = 'DELETE', 'before edit', 'after edit') as change,
        issue_type,
        method,
        issue,
        city,
        state,
        zip,
        _source_updated_at,
        _load_id,
        sysdate() as recorded_at
    from fcc.raw.complaints_stream
    where metadata$isupdate;

-- A task is created suspended.
alter task record_complaint_changes resume;
