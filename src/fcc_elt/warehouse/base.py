"""Load logic shared by both warehouses.

DuckDB and Snowflake accept the same MERGE and audit SQL. They differ only in how files get into a
temporary table, so that is the one method a subclass has to write.
"""

from abc import ABC, abstractmethod
from collections.abc import Iterator, Sequence
from contextlib import contextmanager
from dataclasses import asdict, dataclass, fields
from datetime import UTC, datetime
from pathlib import Path
from typing import Any

from fcc_elt.landing import Manifest
from fcc_elt.schema import LANDING_SCHEMA

LANDED = LANDING_SCHEMA.names
STAGED = "staged_complaints"


@dataclass(frozen=True)
class LoadResult:
    load_id: str
    status: str
    window_from: str | None
    window_to: str | None
    rows_landed: int
    rows_inserted: int
    rows_updated: int
    rows_unchanged: int
    source_row_count: int
    new_columns: str
    finished_at: str
    error: str | None = None


AUDIT_COLUMNS = [field.name for field in fields(LoadResult)]


class Warehouse(ABC):
    @abstractmethod
    def query(self, sql: str, params: Sequence[Any] = ()) -> list[tuple[Any, ...]]:
        """Run one statement and return its rows. Parameters use ? placeholders."""

    @abstractmethod
    def stage(self, files: list[Path]) -> None:
        """Create the temporary table `staged_complaints` and fill it from landing files."""

    @abstractmethod
    def close(self) -> None: ...

    def __enter__(self) -> "Warehouse":
        return self

    def __exit__(self, *_: object) -> None:
        self.close()

    def watermark(self) -> datetime | None:
        """Return the newest source change that a successful load has covered."""
        sql = "select max(window_to) from raw.load_audit where status = 'success'"
        return self.query(sql)[0][0]

    def find_load(self, load_id: str) -> LoadResult | None:
        rows = self.query(
            f"select {', '.join(AUDIT_COLUMNS)} from raw.load_audit"
            " where load_id = ? and status = 'success'",
            [load_id],
        )
        if not rows:
            return None
        values = [v.isoformat() if isinstance(v, datetime) else v for v in rows[0]]
        return LoadResult(*values)

    def load(self, manifest: Manifest, files: list[Path]) -> LoadResult:
        """Merge landed files into raw.complaints, once per load id.

        The merge and its audit row commit together, so the watermark can never move past data that
        is not in the table.
        """
        if done := self.find_load(manifest.load_id):
            return done
        try:
            self.stage(files)  # outside the transaction: DDL commits implicitly in Snowflake
            with self._transaction():
                result = self._merge(manifest)
                self._write_audit(result)
        except Exception as error:
            self._record_failure(manifest, error)
            raise
        return result

    @contextmanager
    def _transaction(self) -> Iterator[None]:
        self.query("begin")
        try:
            yield
        except BaseException:
            self.query("rollback")
            raise
        self.query("commit")

    def _merge(self, manifest: Manifest) -> LoadResult:
        loaded_at = datetime.now(UTC).replace(tzinfo=None)
        before = self._count()
        update = ", ".join(f"{c} = s.{c}" for c in LANDED if c != "ticket_id")
        self.query(
            f"""
            merge into raw.complaints as t
            using (
                select * from {STAGED}
                qualify row_number() over (
                    partition by ticket_id order by _source_updated_at desc
                ) = 1
            ) as s
            on t.ticket_id = s.ticket_id
            when matched and s._source_updated_at > t._source_updated_at then update set
                {update}, _load_id = ?, _loaded_at = ?
            when not matched then insert ({", ".join(LANDED)}, _load_id, _loaded_at)
                values ({", ".join(f"s.{c}" for c in LANDED)}, ?, ?)
            """,
            [manifest.load_id, loaded_at, manifest.load_id, loaded_at],
        )
        inserted = self._count() - before
        written = self.query(
            "select count(*) from raw.complaints where _load_id = ?", [manifest.load_id]
        )[0][0]
        return LoadResult(
            load_id=manifest.load_id,
            status="success",
            window_from=manifest.window_from,
            window_to=manifest.window_to,
            rows_landed=manifest.rows,
            rows_inserted=inserted,
            rows_updated=written - inserted,
            rows_unchanged=manifest.rows - written,
            source_row_count=manifest.source_row_count,
            new_columns=",".join(manifest.new_columns),
            finished_at=loaded_at.isoformat(),
        )

    def _count(self) -> int:
        return self.query("select count(*) from raw.complaints")[0][0]

    def _write_audit(self, result: LoadResult) -> None:
        values = asdict(result)
        self.query(
            f"insert into raw.load_audit ({', '.join(values)})"
            f" values ({', '.join('?' for _ in values)})",
            list(values.values()),
        )

    def _record_failure(self, manifest: Manifest, error: Exception) -> None:
        self._write_audit(
            LoadResult(
                load_id=manifest.load_id,
                status="failed",
                window_from=manifest.window_from,
                window_to=manifest.window_to,
                rows_landed=manifest.rows,
                rows_inserted=0,
                rows_updated=0,
                rows_unchanged=0,
                source_row_count=manifest.source_row_count,
                new_columns=",".join(manifest.new_columns),
                finished_at=datetime.now(UTC).replace(tzinfo=None).isoformat(),
                error=str(error)[:1000],
            )
        )
