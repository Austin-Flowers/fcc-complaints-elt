# FCC complaints ELT

A daily pipeline that copies the FCC's 3.84 million consumer complaints into a warehouse, keeps up with
the FCC's later edits, and answers questions about them with tested dbt models.

[![CI](https://github.com/Austin-Flowers/fcc-complaints-elt/actions/workflows/ci.yml/badge.svg)](https://github.com/Austin-Flowers/fcc-complaints-elt/actions/workflows/ci.yml)

Airflow schedules it, Python extracts and loads, dbt transforms. The same code targets DuckDB (free,
local, used in CI) and Snowflake. The Snowflake half has run on an emulator, not in a real account:
[what was tested, how](#what-was-tested-how). The dbt docs are at
[austin-flowers.github.io/fcc-complaints-elt](https://austin-flowers.github.io/fcc-complaints-elt/).

<picture>
  <source media="(prefers-color-scheme: dark)" srcset="docs/issue-mix-dark.png">
  <img src="docs/issue-mix-light.png" alt="Complaints per month for unwanted calls, billing and availability, 2014 to 2026. Billing rises steeply in July 2026.">
</picture>

## What it found

People choose to file these complaints, choose the category themselves, and the FCC does not verify
them. The numbers describe who complains about what, not how often it happens.

**Phone billing complaints tripled within a year**: 9,882 in the third quarter of 2025, 31,253 in the
same quarter of 2026. The jump starts on 1 July 2026. The data does not say why.

**Unwanted calls came to look local, then less so.** In 2015, 35 % of the caller IDs that could be
compared showed an area code from the consumer's own state. In 2023 it was 60 %, in 2026 so far 47 %.
That fits callers faking nearby numbers, but it is no proof: some callers are local, and only
34 % to 69 % of complaints per year carry a usable number.

**A few people can move a whole state.** Colorado files about twice as many complaints per resident as
the median state, and one ZIP code sends 19 % of them. In Washington, DC, one ZIP code sends half. The
mart carries this share next to the rate, so nobody has to find out the hard way.

<picture>
  <source media="(prefers-color-scheme: dark)" srcset="docs/state-rates-dark.png">
  <img src="docs/state-rates-light.png" alt="Tile map of complaints per 100,000 residents and month by state. DC 31.1, Colorado 20.0, Florida 14.1, most states 7 to 12.">
</picture>

The anomaly mart flags 1 % of state weeks. Its top hits have a story: Puerto Rico in October 2020
(2,592 indecency complaints about TV in two weeks, where 14 complaints a week are normal) and Texas in the
week of the [Blue Alert](https://www.thebarbedwire.com/federal-complaints-over-bullsht-blue-alert-hit-4500/)
that woke the state before 5 am on 4 October 2024.

## How it works

```mermaid
flowchart LR
    api[FCC open data API] -->|pages of changed rows| land[Parquet files<br>by load date]
    land -->|MERGE on ticket id| raw[(raw.complaints<br>raw.load_audit)]
    raw --> gate{quality gate}
    gate -->|publishes the asset| stg[staging]
    stg --> snap[(complaint_history<br>SCD type 2)]
    stg --> int[classified]
    int --> fct[(fct_complaints<br>incremental)]
    fct --> marts[(rates, issue mix,<br>unwanted calls, anomalies)]
    subgraph one [DAG fcc_extract_load, daily]
        land
        raw
        gate
    end
    subgraph two [DAG fcc_transform, when the asset is published]
        stg
        snap
        int
        fct
        marts
    end
```

![Airflow graph of the fcc_transform DAG, each dbt model followed by its tests, all green](docs/airflow-graph.png)

## Measured

On 24 threads and an NVMe disk with DuckDB, by `scripts/benchmark.py`, raw output in
[`results/benchmark.json`](results/benchmark.json):

| | Rows read | New | Unchanged | Extract | Load | dbt build |
|---|---|---|---|---|---|---|
| First load, everything up to 20 December 2026 | 3,812,545 | 3,812,545 | 0 | 924.9 s | 3.8 s | 11.6 s |
| Daily load, the four days after that | 47,958 | 27,023 | 20,935 | 14.1 s | 0.4 s | 6.4 s |
| The same load once more | 23,763 | 0 | 23,763 | 10.8 s | 0.1 s | |
| dbt full refresh for comparison | | | | | | 7.4 s |

Each dbt build is 7 models, 4 seeds, a snapshot and 40 data tests, all passing. At the end the warehouse
held 3,839,568 complaints and the FCC reported the same number.

Two things to read from this. The API is the bottleneck, by far. And at this size the incremental dbt
build saves next to nothing over a full one on DuckDB. It is there for Snowflake, where a full build
scans and rewrites everything on a warehouse billed by the second, and because the snapshot has to be
incremental anyway.

In Airflow the same dbt project took 123 seconds ([`results/airflow_run.json`](results/airflow_run.json)):
33 tasks, one dbt process for each, one at a time. That is the price for seeing, retrying and timing every model
on its own.

## Run it

Needs [uv](https://docs.astral.sh/uv/). Nothing else, no account and no key.

```bash
make setup
make demo      # the committed 1 % sample: load, dbt build, second load, incremental build. A minute.
make test      # 23 tests, including the demo on DuckDB and on the Snowflake emulator, and the DAGs
make run       # everything the FCC has: about 20 minutes the first time, one or two after that
make airflow   # http://localhost:8097, with podman: make airflow COMPOSE=podman-compose
```

On Snowflake: [ten steps from a free trial to a green run](docs/run-on-snowflake.md), and
[notes on roles, clustering and cost](docs/snowflake-notes.md).

## Decisions

**Follow changes, not filing dates.** The FCC wrote 95.2 % of the complaints published since the 2021
import again a day or more later, half of those after four weeks or more. The API does not say what
changed, so a pipeline that asks for "complaints filed since yesterday" cannot know what it missed. So the watermark is
Socrata's `:updated_at`, and the fact table filters on it too.

**Keyset paging.** Each request asks for rows behind the last one seen, by `(:updated_at, id)`. With an
offset, a row edited during the read shifts every later page and a neighbour is skipped in silence.
The tie-break is needed because the import stamped up to 21,030 rows with one timestamp, and it is the ticket
number because Socrata cannot compare its own `:id`.

**Watermark plus three days of overlap.** Rows can become visible behind a watermark already taken. The
overlap re-read 20,935 rows in the measured run and the merge ignored them. The watermark is read from the audit
table, and the audit row commits in the same transaction as the merge.

**A new column is news, a missing one is an error.** Every response names its columns and types. A
missing or retyped column stops the load. A new one is logged and its values are kept as JSON.

**Raw is text.** Dates arrive with years from 0001 to 9999, and "nothing" is spelled NULL, empty and
`None`. Casting happens in dbt staging, where a bad value becomes a NULL that tests can see. The FCC's own
`date_created` is not used: it changed its meaning in September 2020.

**An asset between the DAGs.** dbt starts when the quality gate publishes the raw table, not at a time
that is hopefully late enough. If the gate fails, yesterday's marts stay up.

**Two warehouses, two dialect macros.** Time zone conversion and attaching policies. Everything
else is SQL both understand, at a small price: the anomaly model uses a self-join, because
Snowflake's `median()` takes no window frame.

**Anomalies with medians.** Expected is the median of the previous 26 weeks, spread is the median
absolute deviation, but at least the square root of the expected count. One spike does not hide the next, and
anyone can recompute it by hand.

## What was tested, how

| Part | Tested by |
|---|---|
| Loader, dbt and quality gate on DuckDB | the full data, and tests in CI |
| Airflow DAGs | a full run in Airflow 3.4.1 under podman (picture above), and a test that runs the load DAG |
| Snowflake loader: PUT, COPY INTO, MERGE | [fakesnow](https://github.com/tekumara/fakesnow), an emulator that runs Snowflake SQL on DuckDB |
| dbt on Snowflake: models, snapshot, tests | the dbt-snowflake adapter against fakesnow, first and incremental build |
| Raw tables, stage and file format | the real script on fakesnow, without its grants |
| Roles, warehouses, resource monitor, stream, task, masking, row access | read by sqlfluff's Snowflake parser. Never executed |
| **A real Snowflake account** | **not yet** |

fakesnow is more lenient than Snowflake, so passing there is a good sign and not a guarantee.

## Limits

- Deletions at the source are counted by the quality gate but not removed from the warehouse.
- The snapshot starts with the first run. What a complaint looked like before that is gone. So far it has
  recorded no real edit, because the data was loaded in one day. The tests show it with synthetic edits.
- The complaint center was closed in January 2019 and in
  [October and November 2025](https://docs.fcc.gov/public/attachments/DA-25-922A1.txt) during government
  shutdowns. The gaps are real, and the weeks after them have a lower expected count.
- Rates for 2026 use the 2025 population, the newest there is. Guam, the Virgin Islands, American Samoa
  and the Northern Marianas get counts but no rates.
- DuckDB takes one writer at a time, so Airflow runs the dbt tasks one by one.

## Sources

[FCC consumer complaints](https://opendata.fcc.gov/d/3xyp-aqkj) (public domain),
[Census Bureau population estimates](https://www.census.gov/programs-surveys/popest.html),
[NANPA area codes](https://www.nanpa.com/). Code: MIT.
