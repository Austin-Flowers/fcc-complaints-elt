from datetime import timedelta
from pathlib import Path

import pytest

from fcc_elt.settings import Settings


@pytest.fixture
def settings(tmp_path: Path) -> Settings:
    return Settings(
        data_dir=tmp_path,
        warehouse="duckdb",
        duckdb_path=tmp_path / "fcc.duckdb",
        overlap=timedelta(days=3),
        page_size=2,
    )
