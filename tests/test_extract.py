import json

import pyarrow.parquet as pq
import pytest
from fake_socrata import T0, FakeSocrata, complaint, hours

from fcc_elt.landing import extract, load_dir, part_files
from fcc_elt.schema import BreakingSchemaChange

LOAD = "20260102T000000"


def landed_rows(data_dir):
    files = part_files(load_dir(data_dir, LOAD))
    return [row for file in files for row in pq.read_table(file).to_pylist()]


def test_rows_sharing_one_timestamp_are_split_across_pages_without_loss(tmp_path):
    source = FakeSocrata([complaint(n) for n in range(1, 8)])

    manifest = extract(source.client(), tmp_path, LOAD, since=None, page_size=3)

    assert [row["ticket_id"] for row in landed_rows(tmp_path)] == [1, 2, 3, 4, 5, 6, 7]
    assert (manifest.rows, manifest.parts, manifest.source_row_count) == (7, 3, 7)


def test_an_edit_during_the_read_does_not_hide_another_row(tmp_path):
    """Offset paging fails this test: moving row 1 to the end would shift row 3 onto page one."""
    source = FakeSocrata([complaint(n, T0 + hours(n)) for n in range(1, 5)])
    edited = complaint(1, T0 + hours(9), issue="Speed")
    source.after_request[1] = lambda: source.rows.update({"1": edited})

    extract(source.client(), tmp_path, LOAD, since=None, page_size=2)

    assert [row["ticket_id"] for row in landed_rows(tmp_path)] == [1, 2, 3, 4, 1]


def test_a_crashed_extraction_resumes_behind_the_last_landed_file(tmp_path):
    source = FakeSocrata([complaint(n) for n in range(1, 7)])
    source.fail_on = {3: 400}
    with pytest.raises(Exception, match="400"):
        extract(source.client(), tmp_path, LOAD, since=None, page_size=2)
    assert len(landed_rows(tmp_path)) == 4

    source.requests, source.fail_on = 0, {}
    extract(source.client(), tmp_path, LOAD, since=None, page_size=2)

    assert [row["ticket_id"] for row in landed_rows(tmp_path)] == [1, 2, 3, 4, 5, 6]
    assert source.requests == 3  # the last two rows, an empty page, the row count


def test_temporary_errors_are_retried_and_permanent_ones_are_not(tmp_path):
    source = FakeSocrata([complaint(1)])
    source.fail_on = {1: 503, 2: 429}
    assert extract(source.client(), tmp_path, LOAD, since=None).rows == 1

    source.requests, source.fail_on = 0, {n: 503 for n in range(1, 99)}
    with pytest.raises(RuntimeError, match="gave up after 6 attempts"):
        source.client().row_count()


def test_a_new_column_is_kept_and_reported(tmp_path):
    source = FakeSocrata([complaint(1, severity="high")])
    source.columns["severity"] = "text"

    manifest = extract(source.client(), tmp_path, LOAD, since=None)

    assert manifest.new_columns == ["severity"]
    assert json.loads(landed_rows(tmp_path)[0]["_unmapped"]) == {"severity": "high"}


@pytest.mark.parametrize("change", [lambda c: c.pop("zip"), lambda c: c.update(zip="number")])
def test_a_missing_or_retyped_column_stops_the_load(tmp_path, change):
    source = FakeSocrata([complaint(1)])
    change(source.columns)
    with pytest.raises(BreakingSchemaChange, match="zip"):
        extract(source.client(), tmp_path, LOAD, since=None)
    assert landed_rows(tmp_path) == []
