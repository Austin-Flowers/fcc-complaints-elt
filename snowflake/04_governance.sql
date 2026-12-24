-- Masking and row access. The policies are created here; dbt attaches them to marts.fct_complaints
-- after every build (macros/apply_governance.sql), because a rebuilt table loses its policies.

use role accountadmin;
use schema fcc.governance;

-- The FCC publishes full ZIP codes, so this shows the technique rather than protecting a secret.
-- Three digits keep the region and hide the neighbourhood, the same cut HIPAA uses.
create masking policy if not exists mask_zip as(zip varchar) returns varchar ->
case
    when is_role_in_session('FCC_TRANSFORMER') then zip
    else left(zip, 3) || 'XX'
end;

-- Which states a role may see. '*' means all of them.
create table if not exists state_access (
    role_name varchar not null,
    state varchar not null
);

merge into state_access as t
using (
    select
        column1 as role_name,
        column2 as state
    from
        values
            ('FCC_TRANSFORMER', '*'),
            ('FCC_ANALYST', '*')
) as s
    on t.role_name = s.role_name and t.state = s.state
when not matched then insert (role_name, state) values (s.role_name, s.state);

create row access policy if not exists states_by_role as(row_state varchar) returns boolean ->
exists (
    select 1
    from fcc.governance.state_access as a
    where
        is_role_in_session(a.role_name)
        and (a.state = '*' or a.state = row_state)
);

grant usage on schema fcc.governance to role fcc_transformer;
grant apply on masking policy mask_zip to role fcc_transformer;
grant apply on row access policy states_by_role to role fcc_transformer;
