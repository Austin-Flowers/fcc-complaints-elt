# From a free trial to a green run

Ten steps, about half an hour, most of it waiting for the FCC's server. The scripts have been tested
on an emulator and by a SQL parser, not in a real account (see "What was tested" in the
[README](../README.md#what-was-tested-how)), so expect to fix something small on the way.

1. **Open a trial** at <https://signup.snowflake.com>. Choose the **Enterprise** edition: masking and
   row access policies need it. No credit card is asked for.

2. **Clone and install.**

   ```bash
   git clone https://github.com/Austin-Flowers/fcc-complaints-elt && cd fcc-complaints-elt
   uv sync
   ```

3. **Make a key pair.** Service users cannot log in with a password.

   ```bash
   mkdir -p ~/.snowflake
   openssl genrsa 2048 | openssl pkcs8 -topk8 -inform PEM -out ~/.snowflake/fcc.p8 -nocrypt
   chmod 600 ~/.snowflake/fcc.p8
   openssl rsa -in ~/.snowflake/fcc.p8 -pubout | grep -v '^-' | tr -d '\n'
   ```

   The last command prints the public key. Copy it.

4. **Create roles, warehouses and schemas.** In Snowsight open a SQL file, paste
   [`snowflake/01_roles_and_warehouses.sql`](../snowflake/01_roles_and_warehouses.sql), run all.

5. **Give both service users the key**, in the same place:

   ```sql
   alter user fcc_loader_svc set rsa_public_key = '<public key>';
   alter user fcc_dbt_svc set rsa_public_key = '<public key>';
   ```

   One key for two users is fine for a trial. Use two for anything that stays.

6. **Create the raw tables, the stage, the change log and the policies**: run
   [`02_raw_tables_and_stage.sql`](../snowflake/02_raw_tables_and_stage.sql),
   [`03_change_log_stream.sql`](../snowflake/03_change_log_stream.sql) and
   [`04_governance.sql`](../snowflake/04_governance.sql) in that order.

7. **Point the pipeline at the account.** The account name is `ORGANIZATION-ACCOUNT`, in Snowsight
   under your initials > Account > View account details.

   ```bash
   export FCC_WAREHOUSE=snowflake
   export SNOWFLAKE_ACCOUNT=MYORG-MYACCOUNT
   export SNOWFLAKE_LOADER_USER=FCC_LOADER_SVC
   export SNOWFLAKE_PRIVATE_KEY_FILE=$HOME/.snowflake/fcc.p8
   uv run dbt debug --project-dir dbt --profiles-dir dbt
   ```

8. **Try the committed sample first.** It takes seconds and finds permission problems cheaply.

   ```bash
   FCC_DATA_DIR=sample uv run fcc-elt load --load-id 20261201T000000
   make build
   ```

9. **Load everything.** Remove the sample first, or its watermark will make the pipeline believe the
   history is already there. In Snowsight, as ACCOUNTADMIN:

   ```sql
   truncate table fcc.raw.complaints;
   truncate table fcc.raw.load_audit;
   drop table fcc.marts.fct_complaints;
   drop table fcc.snapshots.complaint_history;
   ```

   ```bash
   make run
   ```

10. **Check it.** Every dbt test should pass, and as an analyst the ZIP codes should be cut to three
    digits:

    ```sql
    grant role fcc_analyst to user <your user>;
    use role fcc_analyst;
    use secondary roles none;
    use warehouse fcc_transform_wh;
    select state, zip, count(*) from fcc.marts.fct_complaints group by all order by 3 desc limit 5;
    ```

The compose file is wired for DuckDB. To run this from Airflow, add the four variables to its
`environment` block, mount the key file, and give the `warehouse` pool eight slots. To remove everything: `drop database fcc`, then drop the two
warehouses, the resource monitor, the three roles and the two users.
