"""Measure the pipeline on the full data and write results/benchmark.json.

    FCC_DATA_DIR=~/data/fcc uv run python scripts/benchmark.py --backfill-until 2026-12-20

1. backfill: every row the FCC last changed up to that day, into an empty warehouse, dbt build
2. incremental: everything since, as a daily run would do it, dbt build
3. the same load again, which must change nothing
4. dbt build --full-refresh, for comparison with the incremental build

The API part takes about 15 minutes and depends mostly on the FCC's server.
"""

import argparse
import json
import os
import platform
import subprocess
import time
from collections import Counter
from collections.abc import Callable
from dataclasses import asdict
from datetime import UTC, datetime
from pathlib import Path
from typing import Any

import duckdb

from fcc_elt.landing import LOAD_ID_FORMAT, load_dir
from fcc_elt.pipeline import extract_changes, load_landed
from fcc_elt.quality import enforce, run_checks
from fcc_elt.settings import Settings
from fcc_elt.warehouse import open_warehouse

ROOT = Path(__file__).parent.parent
RESULTS = ROOT / "results" / "benchmark.json"


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--backfill-until", type=datetime.fromisoformat, required=True)
    until = parser.parse_args().backfill_until
    settings = Settings.from_env()
    if settings.duckdb_path.exists():
        raise SystemExit(f"{settings.duckdb_path} exists: the benchmark starts from nothing")

    results = {
        "measured_at": datetime.now(UTC).isoformat(timespec="seconds"),
        "machine": {
            "threads": os.cpu_count(),
            "python": platform.python_version(),
            "duckdb": duckdb.__version__,
        },
        "backfill_until": until.isoformat(),
        "backfill": load_and_build(settings, until),
        "incremental": load_and_build(settings, None),
        "same_window_again": load(settings, None),
        "dbt_full_refresh": dbt_build(settings, "--full-refresh"),
        "duckdb_file_mb": round(settings.duckdb_path.stat().st_size / 1e6),
    }
    with open_warehouse(settings) as warehouse:
        checks = run_checks(warehouse)
        enforce(checks)
        results["gate"] = [asdict(check) for check in checks]
        results["warehouse"] = dict(
            zip(
                ("complaints", "first_filed_on", "last_filed_on", "changed_a_day_or_more_later"),
                warehouse.query(
                    """
                    select
                        count(*), min(filed_on)::varchar, max(filed_on)::varchar,
                        (
                            select round(100.0 * count_if(
                                source_updated_at >= published_at + interval 1 day
                            ) / count(*), 1)::double
                            from staging.stg_fcc__complaints
                            where published_at > '2021-08-13'  -- after the initial import
                        )
                    from marts.fct_complaints
                    """
                )[0],
                strict=True,
            )
        )
    RESULTS.parent.mkdir(exist_ok=True)
    RESULTS.write_text(json.dumps(results, indent=2) + "\n")
    print(RESULTS.read_text())


def load_and_build(settings: Settings, until: datetime | None) -> dict[str, Any]:
    return load(settings, until) | {"dbt_build": dbt_build(settings)}


def load(settings: Settings, until: datetime | None) -> dict[str, Any]:
    load_id = datetime.now(UTC).strftime(LOAD_ID_FORMAT)
    manifest, extract_seconds = timed(lambda: extract_changes(settings, load_id, until))
    result, load_seconds = timed(lambda: load_landed(settings, load_id))
    files = load_dir(settings.data_dir, load_id).glob("*.parquet")
    return {
        "extract_seconds": extract_seconds,
        "load_seconds": load_seconds,
        "api_pages": manifest.parts,
        "parquet_mb": round(sum(file.stat().st_size for file in files) / 1e6, 1),
        **{name: value for name, value in asdict(result).items() if name.startswith("rows_")},
    }


def dbt_build(settings: Settings, *options: str) -> dict[str, Any]:
    command = ["dbt", "build", "--exclude-resource-type", "unit_test", *options]
    folders = ["--project-dir", str(ROOT / "dbt"), "--profiles-dir", str(ROOT / "dbt")]
    environment = os.environ | {"FCC_DUCKDB_PATH": str(settings.duckdb_path)}
    _, seconds = timed(lambda: subprocess.run(command + folders, env=environment, check=True))
    run = json.loads((ROOT / "dbt" / "target" / "run_results.json").read_text())
    kinds = Counter(result["unique_id"].split(".")[0] for result in run["results"])
    statuses = Counter(result["status"] for result in run["results"])
    fact = next(r for r in run["results"] if r["unique_id"].endswith(".fct_complaints"))
    return {
        "seconds": seconds,
        "fct_complaints_seconds": round(fact["execution_time"], 2),
        "nodes": dict(kinds),
        "statuses": dict(statuses),
    }


def timed[T](work: Callable[[], T]) -> tuple[T, float]:
    started = time.perf_counter()
    result = work()
    return result, round(time.perf_counter() - started, 1)


if __name__ == "__main__":
    main()
