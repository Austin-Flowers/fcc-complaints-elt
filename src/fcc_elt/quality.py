"""Checks on the raw table that must pass before dbt is allowed to run."""

from dataclasses import dataclass
from datetime import UTC, datetime, timedelta

from fcc_elt.warehouse import Warehouse

MAX_MISSING_SHARE = 0.001


@dataclass(frozen=True)
class Check:
    name: str
    passed: bool
    detail: str


class QualityGateFailed(RuntimeError):
    pass


def run_checks(warehouse: Warehouse, max_age: timedelta = timedelta(days=5)) -> list[Check]:
    """Run every check, so one failure does not hide another."""
    rows, tickets, newest, unparsed = warehouse.query(
        """
        select
            count(*),
            count(distinct ticket_id),
            max(_source_updated_at),
            count_if(try_cast(ticket_created as timestamp) is null)
        from raw.complaints
        """
    )[0]
    last_load = warehouse.query(
        "select source_row_count, new_columns from raw.load_audit"
        " where status = 'success' order by load_id desc limit 1"
    )
    if not last_load or newest is None:
        return [Check("a load has succeeded", False, "raw.load_audit has no successful load")]
    source_rows, new_columns = last_load[0]
    gap = source_rows - rows
    age = datetime.now(UTC).replace(tzinfo=None) - newest

    return [
        Check("one row per ticket", rows == tickets, f"{rows:,} rows, {tickets:,} tickets"),
        Check(
            "row count matches the source",
            abs(gap) <= source_rows * MAX_MISSING_SHARE,
            f"{rows:,} here, {source_rows:,} at the FCC, {abs(gap):,} "
            + ("missing" if gap >= 0 else "deleted at the source"),
        ),
        Check("every filing time can be read", unparsed == 0, f"{unparsed:,} unreadable"),
        Check("the data is recent", age <= max_age, f"newest change is {age.days} days old"),
        # Not a failure: new columns are kept in _unmapped until someone models them.
        Check("schema drift", True, f"new columns: {new_columns or 'none'}"),
    ]


def enforce(checks: list[Check]) -> None:
    failed = [f"{check.name} ({check.detail})" for check in checks if not check.passed]
    if failed:
        raise QualityGateFailed("; ".join(failed))
