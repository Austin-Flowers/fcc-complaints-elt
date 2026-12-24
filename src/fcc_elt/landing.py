"""Land API pages as Parquet files, partitioned by load date.

    landing/complaints/load_date=2026-12-24/load_id=20261224T083000/part-00000.parquet
                                                                    _manifest.json

A load is complete when its manifest exists. If a run dies half-way, a retry with the same load id
continues behind the last row of the last file instead of starting again.
"""

import json
import logging
from collections.abc import Callable, Iterable
from dataclasses import asdict, dataclass, field
from datetime import datetime
from pathlib import Path
from typing import Any

import pyarrow as pa
import pyarrow.parquet as pq

from fcc_elt.schema import (
    EXPECTED_COLUMNS,
    IGNORED_COLUMNS,
    LANDING_SCHEMA,
    TEXT_COLUMNS,
    compare,
)
from fcc_elt.socrata import Cursor, SocrataClient, parse_timestamp

LOAD_ID_FORMAT = "%Y%m%dT%H%M%S"

log = logging.getLogger(__name__)


@dataclass(frozen=True)
class Manifest:
    """What one extraction covered. Timestamps are ISO strings, as in the JSON file."""

    load_id: str
    window_from: str | None
    window_to: str | None
    rows: int
    parts: int
    source_row_count: int
    new_columns: list[str] = field(default_factory=list)


def load_dir(data_dir: Path, load_id: str) -> Path:
    load_date = datetime.strptime(load_id, LOAD_ID_FORMAT).date()
    return data_dir / "landing" / "complaints" / f"load_date={load_date}" / f"load_id={load_id}"


def read_manifest(folder: Path) -> Manifest | None:
    path = folder / "_manifest.json"
    return Manifest(**json.loads(path.read_text())) if path.exists() else None


def write_manifest(folder: Path, manifest: Manifest) -> None:
    folder.mkdir(parents=True, exist_ok=True)
    _write_atomically(
        folder / "_manifest.json",
        lambda path: path.write_text(json.dumps(asdict(manifest), indent=2) + "\n"),
    )


def part_files(folder: Path) -> list[Path]:
    return sorted(folder.glob("part-*.parquet"))


def extract(
    client: SocrataClient,
    data_dir: Path,
    load_id: str,
    since: datetime | None,
    until: datetime | None = None,
    page_size: int = 50_000,
) -> Manifest:
    """Land every row changed after `since`. Safe to call again with the same load id."""
    folder = load_dir(data_dir, load_id)
    if manifest := read_manifest(folder):
        log.info("load %s is already landed", load_id)
        return manifest
    folder.mkdir(parents=True, exist_ok=True)

    landed = part_files(folder)
    cursor = _last_row(landed[-1]) if landed else None
    if cursor:
        log.info("resuming load %s after %d files", load_id, len(landed))

    new_columns: set[str] = set()
    for page in client.pages(since, until, cursor, page_size):
        drift = compare(page.columns)
        drift.raise_if_breaking()
        new_columns.update(drift.new)
        path = folder / f"part-{len(landed):05d}.parquet"
        write_part(path, page.rows)
        landed.append(path)
        cursor = _last_row(path)
        log.info("landed %s: %d rows, up to %s", path.name, len(page.rows), cursor.updated_at)

    manifest = Manifest(
        load_id=load_id,
        window_from=since.isoformat() if since else None,
        window_to=cursor.updated_at.isoformat() if cursor else None,
        rows=sum(pq.read_metadata(path).num_rows for path in landed),
        parts=len(landed),
        source_row_count=client.row_count(until),
        new_columns=sorted(new_columns),
    )
    write_manifest(folder, manifest)
    return manifest


def write_part(path: Path, rows: Iterable[dict[str, Any]]) -> None:
    table = pa.Table.from_pylist([_to_landing_row(row) for row in rows], schema=LANDING_SCHEMA)
    _write_atomically(path, lambda tmp: pq.write_table(table, tmp, compression="zstd"))


def _to_landing_row(row: dict[str, Any]) -> dict[str, Any]:
    location = row.get("location_1") or {}
    unmapped = {
        name: value
        for name, value in row.items()
        if name not in EXPECTED_COLUMNS and name not in IGNORED_COLUMNS
    }
    return {
        "ticket_id": int(row["id"]),
        "_source_created_at": parse_timestamp(row[":created_at"]),
        "_source_updated_at": parse_timestamp(row[":updated_at"]),
        **{name: row.get(name) for name in TEXT_COLUMNS},
        "latitude": location.get("latitude"),
        "longitude": location.get("longitude"),
        "_unmapped": json.dumps(unmapped, sort_keys=True) if unmapped else None,
    }


def _last_row(path: Path) -> Cursor:
    table = pq.read_table(path, columns=["_source_updated_at", "ticket_id"])
    last = table.slice(table.num_rows - 1).to_pylist()[0]
    return Cursor(last["_source_updated_at"], last["ticket_id"])


def _write_atomically(path: Path, write: Callable[[Path], object]) -> None:
    """Write next to the target and rename, so a crash never leaves a half-written file."""
    tmp = path.with_name(f".{path.name}.tmp")
    write(tmp)
    tmp.replace(path)
