"""Settings read from environment variables, with defaults that work on a laptop."""

import os
from dataclasses import dataclass
from datetime import timedelta
from pathlib import Path


@dataclass(frozen=True)
class Settings:
    data_dir: Path
    warehouse: str
    duckdb_path: Path
    overlap: timedelta
    page_size: int

    @classmethod
    def from_env(cls) -> "Settings":
        data_dir = Path(os.environ.get("FCC_DATA_DIR", "data")).resolve()
        return cls(
            data_dir=data_dir,
            warehouse=os.environ.get("FCC_WAREHOUSE", "duckdb"),
            duckdb_path=Path(os.environ.get("FCC_DUCKDB_PATH", data_dir / "fcc.duckdb")),
            overlap=timedelta(days=int(os.environ.get("FCC_OVERLAP_DAYS", "3"))),
            page_size=int(os.environ.get("FCC_PAGE_SIZE", "50000")),
        )
