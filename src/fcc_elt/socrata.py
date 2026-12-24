"""A small, polite client for one Socrata dataset."""

import json
import logging
import random
import time
from collections.abc import Callable, Iterator
from dataclasses import dataclass
from datetime import datetime
from typing import Any

import httpx

COMPLAINTS_URL = "https://opendata.fcc.gov/resource/3xyp-aqkj.json"
USER_AGENT = "fcc-elt/1.0 (public data pipeline)"
RETRYABLE_STATUS = {429, 500, 502, 503, 504}
MAX_ATTEMPTS = 6

log = logging.getLogger(__name__)


@dataclass(frozen=True)
class Cursor:
    """Position of the last row read: rows are ordered by (:updated_at, id)."""

    updated_at: datetime
    ticket_id: int


@dataclass(frozen=True)
class Page:
    rows: list[dict[str, Any]]
    columns: dict[str, str]


def to_soql(moment: datetime) -> str:
    return f"'{moment.isoformat(timespec='milliseconds')}Z'"


class SocrataClient:
    def __init__(
        self,
        url: str = COMPLAINTS_URL,
        transport: httpx.BaseTransport | None = None,
        sleep: Callable[[float], None] = time.sleep,
    ) -> None:
        self._url = url
        self._sleep = sleep
        self._http = httpx.Client(
            headers={"User-Agent": USER_AGENT},
            timeout=httpx.Timeout(180, connect=15),
            transport=transport,
        )

    def pages(
        self,
        since: datetime | None,
        until: datetime | None,
        after: Cursor | None,
        page_size: int,
    ) -> Iterator[Page]:
        """Yield rows changed after `since` and up to `until`, resuming behind `after` if given.

        Keyset paging: each request asks for rows behind the last one seen. With OFFSET, a row
        edited while we read would shift every later page by one and a neighbour would be skipped.
        Here an edited row only moves to the end of the order, so it is read again, never lost.
        """
        cursor = after
        while True:
            page = self._get_page(since, until, cursor, page_size)
            if not page.rows:
                return
            yield page
            if len(page.rows) < page_size:
                return
            last = page.rows[-1]
            cursor = Cursor(parse_timestamp(last[":updated_at"]), int(last["id"]))

    def row_count(self, until: datetime | None = None) -> int:
        """Return how many rows the source holds, to check the warehouse against."""
        params = {"$select": "count(*) as n"}
        if until:
            params["$where"] = f":updated_at <= {to_soql(until)}"
        return int(self._get(params).json()[0]["n"])

    def _get_page(
        self,
        since: datetime | None,
        until: datetime | None,
        cursor: Cursor | None,
        page_size: int,
    ) -> Page:
        conditions = []
        if since:
            conditions.append(f":updated_at > {to_soql(since)}")
        if until:
            conditions.append(f":updated_at <= {to_soql(until)}")
        if cursor:
            # The tie-break is needed: the 2021 import stamped up to 21,030 rows with one timestamp.
            # It uses the ticket number because Socrata cannot compare its own :id with > or <.
            at = to_soql(cursor.updated_at)
            conditions.append(
                f"(:updated_at > {at} OR (:updated_at = {at} AND id > {cursor.ticket_id}))"
            )
        params = {"$select": ":*,*", "$order": ":updated_at,id", "$limit": str(page_size)}
        if conditions:
            params["$where"] = " AND ".join(conditions)
        response = self._get(params)
        names = json.loads(response.headers["X-SODA2-Fields"])
        types = json.loads(response.headers["X-SODA2-Types"])
        return Page(response.json(), dict(zip(names, types, strict=True)))

    def _get(self, params: dict[str, str]) -> httpx.Response:
        for attempt in range(1, MAX_ATTEMPTS + 1):
            try:
                response = self._http.get(self._url, params=params)
                if response.status_code not in RETRYABLE_STATUS:
                    response.raise_for_status()
                    return response
                problem = f"HTTP {response.status_code}"
                retry_after = response.headers.get("Retry-After", "")
            except httpx.TransportError as error:
                problem, retry_after = repr(error), ""
            if attempt < MAX_ATTEMPTS:
                delay = float(retry_after) if retry_after.isdigit() else 2**attempt
                log.warning("%s, attempt %d, waiting %.0fs", problem, attempt, delay)
                self._sleep(delay + random.uniform(0, 1))
        raise RuntimeError(f"gave up after {MAX_ATTEMPTS} attempts: {problem}")


def parse_timestamp(value: str) -> datetime:
    """Parse '2026-12-24T06:31:47.129Z' to a naive UTC datetime, the form both warehouses store."""
    return datetime.fromisoformat(value.removesuffix("Z"))
