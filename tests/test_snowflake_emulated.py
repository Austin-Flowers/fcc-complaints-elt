"""The Snowflake loader against fakesnow, an emulator that runs Snowflake SQL on DuckDB.

This proves the statements are well formed and do the right thing in the emulator. It proves
nothing about roles, warehouses, tasks or cost, which fakesnow does not have.
"""

import dataclasses
from pathlib import Path

import fakesnow
import pytest
import snowflake.connector
from fake_socrata import T0, FakeSocrata, complaint, hours

from fcc_elt.pipeline import extract_changes, load_landed
from fcc_elt.warehouse.snowflake import SnowflakeWarehouse

SETUP = Path(__file__).parent.parent / "snowflake" / "02_raw_tables_and_stage.sql"


def setup_statements() -> list[str]:
    """The real setup script, minus the role statements the emulator has no use for."""
    lines = [line.split("--")[0] for line in SETUP.read_text().splitlines()]
    statements = [part.strip() for part in "\n".join(lines).split(";")]
    return [s for s in statements if s and not s.startswith(("use role", "grant"))]


@pytest.fixture
def snowflake_settings(settings, monkeypatch):
    with fakesnow.patch():
        connection = snowflake.connector.connect(database="FCC", schema="RAW", paramstyle="qmark")
        for statement in setup_statements() * 2:  # twice: the script must be safe to run again
            connection.cursor().execute(statement)
        monkeypatch.setattr(
            SnowflakeWarehouse, "from_env", classmethod(lambda cls: cls(connection))
        )
        monkeypatch.setattr(SnowflakeWarehouse, "close", lambda _: None)
        yield dataclasses.replace(settings, warehouse="snowflake"), connection


def test_load_edit_and_reload_on_the_emulator(snowflake_settings):
    settings, connection = snowflake_settings
    source = FakeSocrata([complaint(n) for n in (1, 2, 3)])

    def run(load_id):
        extract_changes(settings, load_id, client=source.client())
        return load_landed(settings, load_id)

    first = run("20260102T000000")
    again = run("20260103T000000")
    source.rows["2"] = complaint(2, T0 + hours(30), issue="Speed")
    edit = run("20260104T000000")

    assert (first.rows_inserted, first.rows_updated) == (3, 0)
    assert (again.rows_inserted, again.rows_updated, again.rows_unchanged) == (0, 0, 3)
    assert (edit.rows_inserted, edit.rows_updated) == (0, 1)
    rows = connection.cursor().execute(
        "select ticket_id, issue, _source_updated_at from raw.complaints order by ticket_id"
    )
    assert rows.fetchall() == [
        (1, "Billing", T0),
        (2, "Speed", T0 + hours(30)),
        (3, "Billing", T0),
    ]
