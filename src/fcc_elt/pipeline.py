"""The two steps of a load, used by the command line and by the Airflow DAG alike."""

import logging
from datetime import datetime

from fcc_elt.landing import Manifest, extract, load_dir, part_files, read_manifest
from fcc_elt.settings import Settings
from fcc_elt.socrata import SocrataClient
from fcc_elt.warehouse import LoadResult, open_warehouse

log = logging.getLogger(__name__)


def extract_changes(
    settings: Settings,
    load_id: str,
    until: datetime | None = None,
    client: SocrataClient | None = None,
) -> Manifest:
    """Land everything the FCC changed since the last successful load, plus the overlap window.

    The overlap re-reads the last few days on purpose. Socrata stamps rows when it writes them but
    shows them when the publish finishes, so a row can appear behind a watermark already taken.
    """
    with open_warehouse(settings) as warehouse:
        watermark = warehouse.watermark()
    since = watermark - settings.overlap if watermark else None
    log.info("watermark %s, reading from %s", watermark, since or "the beginning")
    return extract(
        client or SocrataClient(), settings.data_dir, load_id, since, until, settings.page_size
    )


def load_landed(settings: Settings, load_id: str) -> LoadResult:
    """Merge one landed load into the warehouse. Loading it twice changes nothing."""
    folder = load_dir(settings.data_dir, load_id)
    manifest = read_manifest(folder)
    if manifest is None:
        raise FileNotFoundError(f"{folder} has no manifest: the extraction did not finish")
    with open_warehouse(settings) as warehouse:
        return warehouse.load(manifest, part_files(folder))
