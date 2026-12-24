"""Two DAGs joined by an asset instead of by a clock.

fcc_extract_load   every morning: extract -> load -> quality_gate, which publishes RAW_COMPLAINTS
fcc_transform      whenever RAW_COMPLAINTS is published: dbt, one Airflow task per model

If the gate fails, the asset is not published and dbt does not run: yesterday's marts stay up.
"""

import os
from dataclasses import asdict
from datetime import datetime, timedelta
from pathlib import Path
from typing import Any

from airflow.sdk import Asset, Metadata, dag, get_current_context, task
from cosmos import DbtTaskGroup, ProfileConfig, ProjectConfig, RenderConfig
from cosmos.constants import SourceRenderingBehavior, TestBehavior

PROJECT = Path(os.environ.get("FCC_PROJECT_DIR", Path(__file__).resolve().parent.parent))
RAW_COMPLAINTS = Asset("fcc_raw_complaints")
MARTS = Asset("fcc_marts")

# DuckDB allows one writing process at a time, so every task that opens the warehouse takes a slot
# from this pool. compose.yaml creates it with one slot. On Snowflake, give it eight.
WAREHOUSE_POOL = "warehouse"

DEFAULT_ARGS = {
    "owner": "data-engineering",
    "retries": 3,
    "retry_delay": timedelta(minutes=2),
    "retry_exponential_backoff": True,
    "pool": WAREHOUSE_POOL,
}


@dag(
    # The FCC publishes around 06:30 UTC. An odd minute keeps clear of everyone else's 09:00.
    schedule="17 9 * * *",
    start_date=datetime(2026, 1, 1),
    # A missed day needs no run of its own: the next run reads everything since the watermark.
    catchup=False,
    max_active_runs=1,
    default_args=DEFAULT_ARGS,
    tags=["fcc"],
)
def fcc_extract_load() -> None:
    @task(execution_timeout=timedelta(hours=1))
    def extract() -> str:
        from fcc_elt.landing import LOAD_ID_FORMAT
        from fcc_elt.pipeline import extract_changes
        from fcc_elt.settings import Settings

        # The id comes from the run, not from the clock, so a retry resumes the same load.
        load_id = get_current_context()["dag_run"].run_after.strftime(LOAD_ID_FORMAT)
        extract_changes(Settings.from_env(), load_id)
        return load_id

    @task
    def load(load_id: str) -> dict[str, Any]:
        from fcc_elt.pipeline import load_landed
        from fcc_elt.settings import Settings

        return asdict(load_landed(Settings.from_env(), load_id))

    @task(outlets=[RAW_COMPLAINTS], retries=0)
    def quality_gate(result: dict[str, Any]) -> Any:  # noqa: ANN401
        from fcc_elt.quality import enforce, run_checks
        from fcc_elt.settings import Settings
        from fcc_elt.warehouse import open_warehouse

        with open_warehouse(Settings.from_env()) as warehouse:
            checks = run_checks(warehouse)
        for check in checks:
            print(f"{'ok  ' if check.passed else 'FAIL'} {check.name}: {check.detail}")
        enforce(checks)
        yield Metadata(RAW_COMPLAINTS, extra=result)

    quality_gate(load(extract()))


@dag(
    schedule=[RAW_COMPLAINTS],
    start_date=datetime(2026, 1, 1),
    max_active_runs=1,
    default_args=DEFAULT_ARGS,
    tags=["fcc", "dbt"],
)
def fcc_transform() -> None:
    dbt = DbtTaskGroup(
        group_id="dbt",
        project_config=ProjectConfig(PROJECT / "dbt"),
        profile_config=ProfileConfig(
            profile_name="fcc_complaints",
            target_name=os.environ.get("FCC_WAREHOUSE", "duckdb"),
            profiles_yml_filepath=PROJECT / "dbt" / "profiles.yml",
        ),
        render_config=RenderConfig(
            test_behavior=TestBehavior.AFTER_EACH,
            source_rendering_behavior=SourceRenderingBehavior.WITH_TESTS_OR_FRESHNESS,
            # A test on two models would otherwise run as soon as the first of them is built.
            should_detach_multiple_parents_tests=True,
        ),
        # A failed model or test rarely heals by itself: one retry, for a lost connection.
        default_args={"retries": 1},
    )

    @task(outlets=[MARTS], pool="default_pool")
    def publish_marts() -> None:
        """Runs only if every model and test passed. Dashboards can be scheduled on the asset."""

    dbt >> publish_marts()


fcc_extract_load()
fcc_transform()
