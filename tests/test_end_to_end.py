"""The committed sample through the loader and dbt: a first build, an edit, an incremental build.

Runs twice: on DuckDB, and on fakesnow through dbt-snowflake.
"""

import os
import shutil
import subprocess
from datetime import timedelta
from pathlib import Path

import duckdb
import fakesnow
import pyarrow as pa
import pyarrow.parquet as pq
import pytest
import snowflake.connector
from test_snowflake_emulated import setup_statements

from fcc_elt.landing import Manifest, load_dir, part_files, read_manifest, write_manifest
from fcc_elt.warehouse.duckdb import DuckDBWarehouse
from fcc_elt.warehouse.snowflake import SnowflakeWarehouse

ROOT = Path(__file__).parent.parent
FIRST, SECOND, EDITS = "20261201T000000", "20261220T000000", "20261221T000000"


@pytest.fixture
def landing(tmp_path):
    """The sample's two loads, plus a third with synthetic edits of three complaints."""
    shutil.copytree(ROOT / "sample" / "landing", tmp_path / "landing")
    [first_file] = part_files(load_dir(tmp_path, FIRST))
    rows = pq.read_table(first_file).slice(0, 3).to_pylist()
    for row in rows:
        row["_source_updated_at"] += timedelta(days=3650)
        row["issue"] = "Billing" if row["issue"] != "Billing" else "Speed"
    folder = load_dir(tmp_path, EDITS)
    write_manifest(folder, Manifest(EDITS, None, None, rows=3, parts=1, source_row_count=0))
    pq.write_table(
        pa.Table.from_pylist(rows, pq.read_schema(first_file)), folder / "part-00000.parquet"
    )
    return tmp_path


def dbt(command, profiles_dir, target_dir, **environment):
    folders = {
        "--project-dir": ROOT / "dbt",
        "--profiles-dir": profiles_dir,
        "--target-path": target_dir,
        "--log-path": target_dir,
    }
    result = subprocess.run(
        ["dbt", *command.split(), *(str(part) for pair in folders.items() for part in pair)],
        env=os.environ | environment,
        capture_output=True,
        text=True,
    )
    assert result.returncode == 0, result.stdout[-4000:]


def load(warehouse, landing, load_id):
    folder = load_dir(landing, load_id)
    return warehouse.load(read_manifest(folder), part_files(folder))


def check_builds(query, load_one, run_dbt):
    """`load_one` merges a load id, `run_dbt` runs a dbt command, `query` returns rows."""
    load_one(FIRST)
    run_dbt("build --exclude-resource-type unit_test")
    run_dbt("test --select test_type:unit")
    [(before,)] = query("select count(*) from marts.fct_complaints")

    added = load_one(SECOND)
    edited = load_one(EDITS)
    # `fact_table_matches_staging` runs in here: the incremental result equals a full rebuild.
    run_dbt("build --exclude-resource-type unit_test")

    [(after,)] = query("select count(*) from marts.fct_complaints")
    assert (added.rows_updated, edited.rows_inserted, edited.rows_updated) == (0, 0, 3)
    assert after == before + added.rows_inserted
    versions = query(
        "select complaint_id, count(*), count(dbt_valid_to) from snapshots.complaint_history"
        " group by 1 having count(*) > 1"
    )
    assert [(total, closed) for _, total, closed in versions] == [(2, 1)] * 3


def test_duckdb(landing, tmp_path):
    path = tmp_path / "fcc.duckdb"

    def query(sql):
        with duckdb.connect(str(path), read_only=True) as connection:
            return connection.execute(sql).fetchall()

    def load_one(load_id):
        with DuckDBWarehouse(path) as warehouse:
            return load(warehouse, landing, load_id)

    def run_dbt(command):
        dbt(command, ROOT / "dbt", tmp_path / "target", FCC_DUCKDB_PATH=str(path))

    check_builds(query, load_one, run_dbt)


def test_snowflake_emulator(landing, tmp_path):
    with fakesnow.server() as address:
        connection = snowflake.connector.connect(
            **address, database="FCC", schema="RAW", paramstyle="qmark"
        )
        for statement in setup_statements():
            connection.cursor().execute(statement)
        warehouse = SnowflakeWarehouse(connection)

        def run_dbt(command):
            dbt(
                # The emulator has no masking or row access policies to attach.
                command + ' --vars {"apply_governance":false}',
                ROOT / "tests" / "emulator",
                tmp_path / "target",
                FAKESNOW_HOST=address["host"],
                FAKESNOW_PORT=str(address["port"]),
            )

        check_builds(warehouse.query, lambda load_id: load(warehouse, landing, load_id), run_dbt)
        warehouse.close()
