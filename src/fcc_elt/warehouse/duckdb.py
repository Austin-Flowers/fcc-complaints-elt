"""DuckDB: a file on disk, free, used on a laptop and in CI."""

from collections.abc import Sequence
from pathlib import Path
from typing import Any

import duckdb

from fcc_elt.schema import TEXT_COLUMNS
from fcc_elt.warehouse.base import LANDED, STAGED, Warehouse

RAW_TABLES = f"""
create schema if not exists raw;

create table if not exists raw.complaints (
    ticket_id bigint not null,
    _source_created_at timestamp not null,
    _source_updated_at timestamp not null,
    {", ".join(f"{name} varchar" for name in TEXT_COLUMNS)},
    latitude varchar,
    longitude varchar,
    _unmapped varchar,
    _load_id varchar not null,
    _loaded_at timestamp not null
);

create table if not exists raw.load_audit (
    load_id varchar not null,
    status varchar not null,
    window_from timestamp,
    window_to timestamp,
    rows_landed bigint,
    rows_inserted bigint,
    rows_updated bigint,
    rows_unchanged bigint,
    source_row_count bigint,
    new_columns varchar,
    finished_at timestamp not null,
    error varchar
);
"""


class DuckDBWarehouse(Warehouse):
    def __init__(self, path: Path) -> None:
        path.parent.mkdir(parents=True, exist_ok=True)
        self._connection = duckdb.connect(str(path))
        self._connection.execute(RAW_TABLES)

    def query(self, sql: str, params: Sequence[Any] = ()) -> list[tuple[Any, ...]]:
        return self._connection.execute(sql, params).fetchall()

    def stage(self, files: list[Path]) -> None:
        columns = ", ".join(LANDED)
        source = "read_parquet(?, hive_partitioning = false)" if files else "raw.complaints limit 0"
        self._connection.execute(
            f"create or replace temp table {STAGED} as select {columns} from {source}",
            [[str(file) for file in files]] if files else [],
        )

    def close(self) -> None:
        self._connection.close()
