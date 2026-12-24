-- Roles, warehouses, a spending limit and the database. Safe to run again.
-- Run as ACCOUNTADMIN: only that role can create a resource monitor.

use role accountadmin;

-- Stops the warehouses before a mistake empties the trial. 20 credits a month is far more than the
-- daily run needs (see docs/snowflake-notes.md) and 5 % of a trial's 400 credits.
create resource monitor if not exists fcc_monthly with
credit_quota = 20
frequency = monthly
start_timestamp = immediately
triggers
on 75 percent do notify
on 90 percent do suspend
on 100 percent do suspend_immediate;

-- Two warehouses, so a long dbt run never makes a load wait and each side's cost can be read off
-- the bill. Both sleep after a minute, the shortest time that is billed anyway.
create warehouse if not exists fcc_load_wh
warehouse_size = xsmall
auto_suspend = 60
auto_resume = true
initially_suspended = true
comment = 'PUT, COPY INTO and MERGE of new complaints';
create warehouse if not exists fcc_transform_wh
warehouse_size = xsmall
auto_suspend = 60
auto_resume = true
initially_suspended = true
comment = 'dbt runs and analyst queries';
alter warehouse fcc_load_wh set resource_monitor = fcc_monthly;
alter warehouse fcc_transform_wh set resource_monitor = fcc_monthly;

create database if not exists fcc comment = 'FCC consumer complaints';
create schema if not exists fcc.raw with managed access comment = 'As loaded, never edited by hand';
create schema if not exists fcc.reference with managed access comment = 'dbt seeds';
create schema if not exists fcc.staging with managed access comment = 'dbt views on raw';
create schema if not exists fcc.snapshots with managed access comment = 'dbt history of edits';
create schema if not exists fcc.marts with managed access comment = 'What analysts read';
create schema if not exists fcc.governance with managed access comment = 'Policies and mappings';

create role if not exists fcc_loader comment = 'Writes raw, reads nothing else';
create role if not exists fcc_transformer comment = 'Reads raw, owns what dbt builds';
create role if not exists fcc_analyst comment = 'Reads the marts';
-- Roles roll up to SYSADMIN, so an administrator sees every object without separate grants.
grant role fcc_loader to role sysadmin;
grant role fcc_transformer to role sysadmin;
grant role fcc_analyst to role sysadmin;

grant usage on warehouse fcc_load_wh to role fcc_loader;
grant usage on warehouse fcc_transform_wh to role fcc_transformer;
grant usage on warehouse fcc_transform_wh to role fcc_analyst;

grant usage on database fcc to role fcc_loader;
grant usage on database fcc to role fcc_transformer;
grant usage on database fcc to role fcc_analyst;

grant usage on schema fcc.raw to role fcc_loader;
grant usage on schema fcc.raw to role fcc_transformer;
grant usage on schema fcc.marts to role fcc_analyst;
grant usage, create table, create view on schema fcc.reference to role fcc_transformer;
grant usage, create table, create view on schema fcc.staging to role fcc_transformer;
grant usage, create table, create view on schema fcc.snapshots to role fcc_transformer;
grant usage, create table, create view on schema fcc.marts to role fcc_transformer;

-- Future grants: dbt replaces tables, and a replaced table would otherwise lose its readers.
grant select on future tables in schema fcc.raw to role fcc_transformer;
grant select on future tables in schema fcc.marts to role fcc_analyst;

-- Service users log in with a key pair and cannot use a password.
create user if not exists fcc_loader_svc
    type = service
    default_role = fcc_loader
    default_warehouse = fcc_load_wh;
create user if not exists fcc_dbt_svc
    type = service
    default_role = fcc_transformer
    default_warehouse = fcc_transform_wh;
grant role fcc_loader to user fcc_loader_svc;
grant role fcc_transformer to user fcc_dbt_svc;
