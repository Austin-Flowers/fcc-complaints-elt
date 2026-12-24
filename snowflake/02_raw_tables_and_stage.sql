-- The landing stage and the two raw tables the loader writes to. Safe to run again.

use role accountadmin;
use schema fcc.raw;

create file format if not exists parquet_landing
    type = parquet
    use_logical_type = true  -- without it Parquet timestamps arrive as plain integers
    comment = 'Files written by fcc_elt.landing';

create stage if not exists landing
    file_format = parquet_landing
    comment = 'One folder per load: YYYYMMDDTHHMMSS/part-NNNNN.parquet';

create table if not exists complaints (
    ticket_id bigint not null,
    _source_created_at timestamp_ntz not null,
    _source_updated_at timestamp_ntz not null,
    ticket_created varchar,
    date_created varchar,
    issue_date varchar,
    issue_time varchar,
    issue_type varchar,
    method varchar,
    issue varchar,
    caller_id_number varchar,
    type_of_call_or_messge varchar,
    advertiser_business_phone_number varchar,
    city varchar,
    state varchar,
    zip varchar,
    type_of_property_goods_or_services varchar,
    latitude varchar,
    longitude varchar,
    _unmapped varchar,
    _load_id varchar not null,
    _loaded_at timestamp_ntz not null
);

create table if not exists load_audit (
    load_id varchar not null,
    status varchar not null,
    window_from timestamp_ntz,
    window_to timestamp_ntz,
    rows_landed bigint,
    rows_inserted bigint,
    rows_updated bigint,
    rows_unchanged bigint,
    source_row_count bigint,
    new_columns varchar,
    finished_at timestamp_ntz not null,
    error varchar
);

grant usage on file format parquet_landing to role fcc_loader;
grant read, write on stage landing to role fcc_loader;
grant select, insert, update on table complaints to role fcc_loader;
grant select, insert on table load_audit to role fcc_loader;
