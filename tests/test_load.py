from datetime import timedelta

import pytest
from fake_socrata import T0, FakeSocrata, complaint, hours

from fcc_elt.pipeline import extract_changes, load_landed
from fcc_elt.quality import QualityGateFailed, enforce, run_checks
from fcc_elt.warehouse import open_warehouse


def run(settings, source, load_id):
    extract_changes(settings, load_id, client=source.client())
    return load_landed(settings, load_id)


def raw(settings, columns="ticket_id, issue"):
    with open_warehouse(settings) as warehouse:
        return warehouse.query(f"select {columns} from raw.complaints order by ticket_id")


def test_loading_again_adds_nothing(settings):
    source = FakeSocrata([complaint(n) for n in (1, 2, 3)])
    first = run(settings, source, "20260102T000000")
    before = raw(settings, "*")

    same_load = run(settings, source, "20260102T000000")
    next_load = run(settings, source, "20260103T000000")

    assert (first.rows_inserted, first.rows_updated) == (3, 0)
    assert same_load == first
    assert (next_load.rows_landed, next_load.rows_unchanged) == (3, 3)
    assert raw(settings, "*") == before


def test_an_edited_complaint_replaces_the_old_version(settings):
    source = FakeSocrata([complaint(1), complaint(2)])
    run(settings, source, "20260102T000000")
    source.rows["1"] = complaint(1, T0 + hours(30), issue="Speed")

    result = run(settings, source, "20260103T000000")

    assert (result.rows_inserted, result.rows_updated) == (0, 1)
    assert raw(settings) == [(1, "Speed"), (2, "Billing")]


def test_a_row_that_shows_up_behind_the_watermark_is_still_loaded(settings):
    source = FakeSocrata([complaint(1, T0 + hours(48))])
    run(settings, source, "20260103T000000")
    source.rows["2"] = complaint(2, T0 + hours(1))

    run(settings, source, "20260104T000000")

    assert raw(settings, "ticket_id") == [(1,), (2,)]


def test_two_versions_in_one_load_leave_the_newer_one(settings):
    source = FakeSocrata([complaint(n, T0 + hours(n)) for n in (1, 2, 3)])
    edited = complaint(1, T0 + hours(9), issue="Speed")
    source.after_request[1] = lambda: source.rows.update({"1": edited})

    result = run(settings, source, "20260102T000000")

    assert result.rows_landed == 4
    assert raw(settings) == [(1, "Speed"), (2, "Billing"), (3, "Billing")]


def test_a_failed_merge_leaves_table_and_watermark_alone(settings, monkeypatch):
    source = FakeSocrata([complaint(1)])
    run(settings, source, "20260102T000000")
    source.rows["2"] = complaint(2, T0 + hours(50))
    extract_changes(settings, "20260104T000000", client=source.client())

    with monkeypatch.context() as patch:
        patch.setattr(
            "fcc_elt.warehouse.base.Warehouse._count", lambda _: (_ for _ in ()).throw(OSError)
        )
        with pytest.raises(OSError):
            load_landed(settings, "20260104T000000")
    with open_warehouse(settings) as warehouse:
        assert warehouse.watermark() == T0
        failed = warehouse.query("select status from raw.load_audit order by finished_at")
        assert failed == [("success",), ("failed",)]
    assert raw(settings, "ticket_id") == [(1,)]

    assert load_landed(settings, "20260104T000000").rows_inserted == 1


def test_an_unfinished_extraction_cannot_be_loaded(settings):
    with pytest.raises(FileNotFoundError, match="no manifest"):
        load_landed(settings, "20260102T000000")


def test_the_gate_passes_good_data_and_names_every_problem(settings):
    source = FakeSocrata([complaint(n) for n in (1, 2)])
    run(settings, source, "20260102T000000")
    ages = timedelta(days=100_000)
    with open_warehouse(settings) as warehouse:
        enforce(run_checks(warehouse, ages))

        warehouse.query("insert into raw.complaints select * from raw.complaints where ticket_id=1")
        warehouse.query("update raw.complaints set ticket_created = 'soon' where ticket_id = 2")
        with pytest.raises(QualityGateFailed) as failure:
            enforce(run_checks(warehouse, ages))
    for problem in ("one row per ticket", "row count matches", "filing time"):
        assert problem in str(failure.value)


def test_the_gate_fails_on_an_empty_warehouse(settings):
    with open_warehouse(settings) as warehouse, pytest.raises(QualityGateFailed):
        enforce(run_checks(warehouse))
