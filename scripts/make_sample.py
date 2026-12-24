"""Cut the committed sample out of a full landing folder: every complaint whose number ends in 00.

    uv run python scripts/make_sample.py ~/data/landing/complaints/load_date=.../load_id=...

The sample is split at 1 December 2026 into two loads, so CI can run a first build and an
incremental one. The last seven digits of phone numbers are replaced: a spoofed caller ID often
belongs to someone who has nothing to do with the call, and the models only use the area code.
"""

import shutil
import sys
from pathlib import Path

import duckdb

from fcc_elt.landing import Manifest, load_dir, write_manifest
from fcc_elt.schema import LANDING_SCHEMA

SAMPLE = Path(__file__).parent.parent / "sample"
SPLIT = "2026-12-01"
LOADS = {"20261201T000000": f"<= '{SPLIT}'", "20261220T000000": f"> '{SPLIT}'"}
PHONE_COLUMNS = ("caller_id_number", "advertiser_business_phone_number")


def main(full_load: Path) -> None:
    columns = ", ".join(
        # 555-0100 to 555-0199 is reserved for fiction.
        f"case when {name} like '___-___-____' then"
        f" left({name}, 4) || '555-01' || right({name}, 2) else {name} end as {name}"
        if name in PHONE_COLUMNS
        else name
        for name in LANDING_SCHEMA.names
    )
    shutil.rmtree(SAMPLE / "landing", ignore_errors=True)
    connection = duckdb.connect()
    total = 0
    since = None
    for load_id, condition in LOADS.items():
        folder = load_dir(SAMPLE, load_id)
        folder.mkdir(parents=True)
        path = folder / "part-00000.parquet"
        connection.execute(
            f"""
            copy (
                select {columns}
                from read_parquet('{full_load}/part-*.parquet', hive_partitioning = false)
                where ticket_id % 100 = 0 and _source_updated_at {condition}
                order by _source_updated_at, ticket_id
            ) to '{path}' (format parquet, compression zstd)
            """
        )
        rows, newest = connection.execute(
            f"select count(*), max(_source_updated_at) from read_parquet('{path}')"
        ).fetchone()
        total += rows
        until = newest.isoformat()
        write_manifest(
            folder,
            Manifest(load_id, since, until, rows, parts=1, source_row_count=total),
        )
        since = until
        print(f"{load_id}: {rows:,} rows, {path.stat().st_size / 1e6:.1f} MB")


if __name__ == "__main__":
    main(Path(sys.argv[1]).resolve())
