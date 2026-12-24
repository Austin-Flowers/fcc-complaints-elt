"""Rebuild the two seeds that come from public files. The CSVs are committed.

state_population   US Census Bureau, Population Estimates Program (public domain)
area_codes         North American Numbering Plan Administrator, public NPA report
"""

import csv
import io
from pathlib import Path

import httpx

CENSUS = "https://www2.census.gov/programs-surveys/popest/datasets"
# (file, years to take from it, vintage). The older file covers what the newer one leaves out.
POPULATION_FILES = [
    (f"{CENSUS}/2010-2020/state/totals/nst-est2020-alldata.csv", range(2014, 2020), 2020),
    (f"{CENSUS}/2020-2025/state/totals/NST-EST2025-ALLDATA.csv", range(2020, 2026), 2025),
]
AREA_CODES = "https://reports.nanpa.com/public/npa_report.csv"

SEEDS = Path(__file__).parent.parent / "dbt" / "seeds"
STATE_LEVEL = "040"  # the Census files also hold totals for the nation, regions and divisions


def main() -> None:
    with (SEEDS / "states.csv").open() as file:
        codes = {row["state_name"]: row["state"] for row in csv.DictReader(file)}
    write(
        "state_population",
        ["state", "year", "population", "census_vintage"],
        [
            [codes[row["NAME"]], year, row[f"POPESTIMATE{year}"], vintage]
            for url, years, vintage in POPULATION_FILES
            for row in csv.DictReader(io.StringIO(fetch(url)))
            for year in years
            if row["SUMLEV"] == STATE_LEVEL
        ],
    )
    # The report starts with a "File Date" line above the header.
    report = fetch(AREA_CODES).split("\n", 1)[1]
    write(
        "area_codes",
        ["area_code", "state"],
        [
            [row["NPA_ID"], row["LOCATION"]]
            for row in csv.DictReader(io.StringIO(report))
            if row["COUNTRY"] == "US" and row["IN_SERVICE"] == "Y" and len(row["LOCATION"]) == 2
        ],
    )


def fetch(url: str) -> str:
    response = httpx.get(url, timeout=60, follow_redirects=True)
    response.raise_for_status()
    return response.content.decode("latin-1")


def write(name: str, header: list[str], rows: list[list[object]]) -> None:
    with (SEEDS / f"{name}.csv").open("w", newline="") as file:
        writer = csv.writer(file, lineterminator="\n")
        writer.writerow(header)
        writer.writerows(sorted(rows))
    print(f"{name}: {len(rows)} rows")


if __name__ == "__main__":
    main()
