"""Snowflake: files go to an internal stage with PUT, then COPY INTO a temporary table.

The database, roles, stage and raw tables come from the scripts in snowflake/. The loader's role
cannot create them, so there is no DDL here except the temporary table.
"""

import os
from collections.abc import Sequence
from pathlib import Path
from typing import Any

import snowflake.connector

from fcc_elt.warehouse.base import LANDED, STAGED, Warehouse

CONNECTION_VARIABLES = {
    "account": "SNOWFLAKE_ACCOUNT",
    "user": "SNOWFLAKE_LOADER_USER",
    "private_key_file": "SNOWFLAKE_PRIVATE_KEY_FILE",
}


class SnowflakeWarehouse(Warehouse):
    def __init__(self, connection: snowflake.connector.SnowflakeConnection) -> None:
        self._connection = connection

    @classmethod
    def from_env(cls) -> "SnowflakeWarehouse":
        missing = [name for name in CONNECTION_VARIABLES.values() if not os.environ.get(name)]
        if missing:
            raise ValueError(f"set {', '.join(missing)} to load into Snowflake")
        return cls(
            snowflake.connector.connect(
                **{key: os.environ[name] for key, name in CONNECTION_VARIABLES.items()},
                authenticator="SNOWFLAKE_JWT",
                role="FCC_LOADER",
                warehouse="FCC_LOAD_WH",
                database="FCC",
                schema="RAW",
                paramstyle="qmark",
                session_parameters={"QUERY_TAG": "fcc_elt_load", "TIMEZONE": "UTC"},
            )
        )

    def query(self, sql: str, params: Sequence[Any] = ()) -> list[tuple[Any, ...]]:
        with self._connection.cursor() as cursor:
            return cursor.execute(sql, params or None).fetchall()

    def stage(self, files: list[Path]) -> None:
        self.query(
            f"create or replace temporary table {STAGED} as"
            f" select {', '.join(LANDED)} from raw.complaints limit 0"
        )
        if not files:
            return
        # Each load has its own folder in the stage, so a retried PUT only overwrites its own files.
        load_id = files[0].parent.name.removeprefix("load_id=")
        folder = f"@raw.landing/{load_id}"
        for file in files:
            self.query(f"put 'file://{file}' {folder} auto_compress = false overwrite = true")
        self.query(
            f"copy into {STAGED} from {folder}/"
            " file_format = (format_name = 'raw.parquet_landing')"
            " match_by_column_name = case_insensitive"
        )

    def close(self) -> None:
        self._connection.close()
