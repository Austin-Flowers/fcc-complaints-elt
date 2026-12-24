"""One interface, two warehouses. Imports are lazy: DuckDB users never load the Snowflake driver."""

from fcc_elt.settings import Settings
from fcc_elt.warehouse.base import LoadResult, Warehouse

__all__ = ["LoadResult", "Warehouse", "open_warehouse"]


def open_warehouse(settings: Settings) -> Warehouse:
    if settings.warehouse == "duckdb":
        from fcc_elt.warehouse.duckdb import DuckDBWarehouse

        return DuckDBWarehouse(settings.duckdb_path)
    if settings.warehouse == "snowflake":
        from fcc_elt.warehouse.snowflake import SnowflakeWarehouse

        return SnowflakeWarehouse.from_env()
    raise ValueError(f"FCC_WAREHOUSE must be duckdb or snowflake, not {settings.warehouse!r}")
