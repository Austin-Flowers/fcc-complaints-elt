"""An in-memory stand-in for the FCC endpoint that answers the few queries the client sends."""

import json
import re
from datetime import datetime, timedelta
from typing import Any

import httpx

from fcc_elt.schema import EXPECTED_COLUMNS
from fcc_elt.socrata import SocrataClient, parse_timestamp

T0 = datetime(2026, 1, 1)


def complaint(ticket: int, updated: datetime = T0, **fields: Any) -> dict[str, Any]:
    stamp = updated.isoformat(timespec="milliseconds") + "Z"
    return {
        ":id": f"row-{ticket}",
        ":created_at": stamp,
        ":updated_at": stamp,
        "id": str(ticket),
        "ticket_created": stamp,
        "issue_type": "Phone",
        "issue": "Billing",
        "state": "TX",
        **fields,
    }


class FakeSocrata:
    def __init__(self, rows: list[dict[str, Any]]) -> None:
        self.rows = {row["id"]: row for row in rows}
        self.columns = dict(EXPECTED_COLUMNS)
        self.requests = 0
        self.fail_on: dict[int, int] = {}  # request number -> HTTP status
        self.after_request: dict[int, Any] = {}  # request number -> function to run afterwards

    def client(self) -> SocrataClient:
        return SocrataClient(transport=httpx.MockTransport(self._answer), sleep=lambda _: None)

    def _answer(self, request: httpx.Request) -> httpx.Response:
        self.requests += 1
        if status := self.fail_on.get(self.requests):
            return httpx.Response(status)
        params = request.url.params
        rows = [row for row in self.rows.values() if self._matches(row, params.get("$where", ""))]
        if params["$select"].startswith("count"):
            return httpx.Response(200, json=[{"n": str(len(rows))}])
        rows.sort(key=lambda row: (row[":updated_at"], int(row["id"])))
        headers = {
            "X-SODA2-Fields": json.dumps(list(self.columns)),
            "X-SODA2-Types": json.dumps(list(self.columns.values())),
        }
        response = httpx.Response(200, json=rows[: int(params["$limit"])], headers=headers)
        self.after_request.get(self.requests, lambda: None)()
        return response

    @staticmethod
    def _matches(row: dict[str, Any], where: str) -> bool:
        key = (parse_timestamp(row[":updated_at"]), int(row["id"]))
        tie = re.search(r"\(:updated_at > '(\S+)' OR .* id > (\d+)\)\)", where)
        if tie and key <= (parse_timestamp(tie[1]), int(tie[2])):
            return False
        since = re.search(r"(?<!\():updated_at > '(\S+)'", where)
        until = re.search(r":updated_at <= '(\S+)'", where)
        return (not since or key[0] > parse_timestamp(since[1])) and (
            not until or key[0] <= parse_timestamp(until[1])
        )


def hours(count: float) -> timedelta:
    return timedelta(hours=count)
