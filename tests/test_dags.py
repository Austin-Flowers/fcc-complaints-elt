"""The DAGs in a real Airflow, with a throwaway metadata database and a fake FCC."""

import subprocess
from datetime import UTC, datetime
from importlib.util import find_spec
from pathlib import Path

import pytest
from fake_socrata import FakeSocrata, complaint

from fcc_elt import pipeline
from fcc_elt.settings import Settings
from fcc_elt.warehouse import open_warehouse

DAGS = Path(__file__).parent.parent / "dags"

# find_spec instead of an import: Airflow reads its settings once, when it is first imported, and
# the fixture below has to set them before that.
pytestmark = pytest.mark.skipif(find_spec("airflow") is None, reason="needs --group airflow")


@pytest.fixture(scope="module")
def dagbag(tmp_path_factory):
    home = tmp_path_factory.mktemp("airflow")
    with pytest.MonkeyPatch.context() as patch:
        patch.setenv("AIRFLOW_HOME", str(home))
        patch.setenv("AIRFLOW__CORE__LOAD_EXAMPLES", "false")
        patch.setenv("AIRFLOW__CORE__DAGS_FOLDER", str(DAGS))
        patch.setenv("FCC_DATA_DIR", str(home / "data"))
        patch.setenv("FCC_DUCKDB_PATH", str(home / "data" / "fcc.duckdb"))
        for command in (["db", "migrate"], ["pools", "set", "warehouse", "1", "tests"]):
            subprocess.run(["airflow", *command], check=True, capture_output=True)

        from airflow.dag_processing.dagbag import DagBag

        yield DagBag(str(DAGS))


def test_dags_import(dagbag):
    assert dagbag.import_errors == {}
    assert set(dagbag.dags) == {"fcc_extract_load", "fcc_transform"}


def test_dbt_starts_only_after_the_gate(dagbag):
    extract_load, transform = dagbag.dags["fcc_extract_load"], dagbag.dags["fcc_transform"]
    publishers = [task.task_id for task in extract_load.tasks if task.outlets]
    assert publishers == ["quality_gate"]
    assert extract_load.get_task("quality_gate").upstream_task_ids == {"load"}
    [published] = extract_load.get_task("quality_gate").outlets
    [awaited] = transform.timetable.asset_condition.objects
    assert published.name == awaited.name


def test_every_dbt_node_is_a_task_and_marts_are_published_last(dagbag):
    transform = dagbag.dags["fcc_transform"]
    for model in (DAGS.parent / "dbt" / "models").rglob("*.sql"):
        assert transform.has_task(f"dbt.{model.stem}.run")
    assert [task.task_id for task in transform.leaves] == ["publish_marts"]


def test_tasks_that_open_the_warehouse_share_one_pool(dagbag):
    pools = {task.task_id: task.pool for dag in dagbag.dags.values() for task in dag.tasks}
    assert {name for name, pool in pools.items() if pool != "warehouse"} == {"publish_marts"}


def test_a_run_loads_the_warehouse(dagbag, monkeypatch):
    now = datetime.now(UTC).replace(tzinfo=None, microsecond=0)
    source = FakeSocrata([complaint(n, now) for n in range(1, 6)])
    monkeypatch.setattr(pipeline, "SocrataClient", source.client)

    run = dagbag.dags["fcc_extract_load"].test()

    assert run.state == "success"
    with open_warehouse(Settings.from_env()) as warehouse:
        assert warehouse.query("select count(*) from raw.complaints") == [(5,)]
