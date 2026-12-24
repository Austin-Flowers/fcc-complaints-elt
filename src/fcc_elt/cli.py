"""Command line: fcc-elt run | extract | load | check"""

import argparse
import logging
import time
from datetime import UTC, datetime, timedelta

from fcc_elt.landing import LOAD_ID_FORMAT
from fcc_elt.pipeline import extract_changes, load_landed
from fcc_elt.quality import enforce, run_checks
from fcc_elt.settings import Settings
from fcc_elt.warehouse import open_warehouse


def main() -> None:
    logging.basicConfig(level=logging.INFO, format="%(asctime)s %(message)s", datefmt="%H:%M:%S")
    logging.getLogger("httpx").setLevel(logging.WARNING)
    arguments = _parse_arguments()
    settings = Settings.from_env()

    if arguments.command in ("run", "extract"):
        started = time.monotonic()
        manifest = extract_changes(settings, arguments.load_id, arguments.until)
        seconds = time.monotonic() - started
        print(f"extracted {manifest.rows:,} rows in {manifest.parts} files, {seconds:.1f}s")
    if arguments.command in ("run", "load"):
        started = time.monotonic()
        result = load_landed(settings, arguments.load_id)
        print(
            f"loaded {result.load_id}: {result.rows_inserted:,} inserted,"
            f" {result.rows_updated:,} updated, {result.rows_unchanged:,} unchanged,"
            f" {time.monotonic() - started:.1f}s"
        )
    if arguments.command in ("run", "check"):
        with open_warehouse(settings) as warehouse:
            checks = run_checks(warehouse, timedelta(days=arguments.max_age_days))
        for check in checks:
            print(f"{'ok  ' if check.passed else 'FAIL'} {check.name}: {check.detail}")
        enforce(checks)


def _parse_arguments() -> argparse.Namespace:
    parser = argparse.ArgumentParser(prog="fcc-elt", description=__doc__)
    parser.add_argument("command", choices=["run", "extract", "load", "check"])
    parser.add_argument(
        "--load-id",
        default=datetime.now(UTC).strftime(LOAD_ID_FORMAT),
        help="UTC time as YYYYMMDDTHHMMSS; reuse one to resume or repeat a load",
    )
    parser.add_argument(
        "--until",
        type=datetime.fromisoformat,
        help="only read rows the FCC last changed up to this UTC time",
    )
    parser.add_argument("--max-age-days", type=int, default=5)
    return parser.parse_args()


if __name__ == "__main__":
    main()
