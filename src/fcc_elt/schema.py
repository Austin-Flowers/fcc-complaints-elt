"""The columns this pipeline expects from the FCC, and how a response is compared with them.

A missing or retyped column stops the load: silently writing NULLs into a complaints table is worse
than a late one. A new column does not stop it. Its values land in the `_unmapped` JSON column, so
nothing is lost while someone decides whether to model it.
"""

from collections.abc import Mapping
from dataclasses import dataclass

import pyarrow as pa

# Socrata name -> Socrata type. "type_of_call_or_messge" is the publisher's spelling.
EXPECTED_COLUMNS = {
    "id": "number",
    "ticket_created": "fixed_timestamp",
    "date_created": "floating_timestamp",
    "issue_date": "floating_timestamp",
    "issue_time": "text",
    "issue_type": "text",
    "method": "text",
    "issue": "text",
    "caller_id_number": "text",
    "type_of_call_or_messge": "text",
    "advertiser_business_phone_number": "text",
    "city": "text",
    "state": "text",
    "zip": "text",
    "location_1": "location",
    "type_of_property_goods_or_services": "text",
    ":created_at": "fixed_timestamp",
    ":updated_at": "fixed_timestamp",
}

# System and derived fields that are always present and never needed.
IGNORED_COLUMNS = {":id", ":version", ":@computed_region_5ic8_3ue4"}

TEXT_COLUMNS = [
    name
    for name in EXPECTED_COLUMNS
    if not name.startswith(":") and name not in ("id", "location_1")
]

# Keys and change timestamps are typed because the merge depends on them. Everything else stays the
# text the API sent; dbt staging does the casting, where a bad value can be seen and tested.
LANDING_SCHEMA = pa.schema(
    [
        ("ticket_id", pa.int64()),
        ("_source_created_at", pa.timestamp("ms")),
        ("_source_updated_at", pa.timestamp("ms")),
        *[(name, pa.string()) for name in TEXT_COLUMNS],
        ("latitude", pa.string()),
        ("longitude", pa.string()),
        ("_unmapped", pa.string()),
    ]
)


class BreakingSchemaChange(RuntimeError):
    """The source dropped or retyped a column the pipeline depends on."""


@dataclass(frozen=True)
class Drift:
    missing: list[str]
    retyped: list[str]
    new: list[str]

    def raise_if_breaking(self) -> None:
        if self.missing or self.retyped:
            raise BreakingSchemaChange(f"missing columns {self.missing}, retyped {self.retyped}")


def compare(actual: Mapping[str, str]) -> Drift:
    """Compare the columns of a response (name -> Socrata type) with the expected ones."""
    return Drift(
        missing=sorted(EXPECTED_COLUMNS.keys() - actual.keys()),
        retyped=sorted(
            f"{name}: {expected} -> {actual[name]}"
            for name, expected in EXPECTED_COLUMNS.items()
            if name in actual and actual[name] != expected
        ),
        new=sorted(actual.keys() - EXPECTED_COLUMNS.keys() - IGNORED_COLUMNS),
    )
