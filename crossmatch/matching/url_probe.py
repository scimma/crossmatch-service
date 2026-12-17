"""The periodic probe of catalog URLs that are failing.

A probe tells whether a failing copy of a catalog answers again: it opens the
copy without its point map (SkyMapper's is 1.6 GB) and reads a row of real
data. The read goes through the worker's default Dask client, so it runs on the
cluster and under ``_read_with_retry``, which releases the erred futures of a
failed read; otherwise the next probe of the same copy would get the stored
error back instead of reading again.
"""

import hats
from celery.exceptions import SoftTimeLimitExceeded
from django.conf import settings
from lsdb.loaders.hats.read_hats import _read_dataset

from core.log import get_logger
from matching.catalog import _read_with_retry
from matching.url_state import DatabaseUrlState, catalog_urls

logger = get_logger(__name__)


def probe_url(catalog_config: dict, url: str) -> None:
    """Read a row of real data from one copy of a catalog.

    Args:
        catalog_config: The catalog's ``CROSSMATCH_CATALOGS`` entry.
        url: The copy to probe.

    Raises:
        Exception: Whatever the read raised once its retries ran out.
    """

    def _read():
        structure = hats.read_hats(url, read_moc=False)
        catalog = _read_dataset(structure, columns=[catalog_config['source_id_column']])
        return catalog.head(1)

    _read_with_retry(_read, catalog_config['name'])


def failing_urls_to_probe() -> list[tuple[str, str]]:
    """The (catalog, url) pairs in a failure period, across configured catalogs.

    One catalog whose state cannot be read is logged and left out, so it never
    stops the others from being probed.

    Returns:
        The pairs to probe.
    """
    state = DatabaseUrlState()
    pairs = []
    for catalog_config in settings.CROSSMATCH_CATALOGS:
        try:
            urls = state.failing_urls(catalog_config)
        except Exception:  # noqa: BLE001 -- one catalog must not stop the others
            logger.exception(
                'Could not read catalog URL health for the probe',
                catalog=catalog_config['name'],
            )
            continue
        pairs.extend((catalog_config['name'], url) for url in urls)
    return pairs


def probe_and_record(catalog_name: str, url: str) -> None:
    """Probe one copy and record whether it answered.

    A URL no longer configured is skipped. A probe cut off by its task's soft
    time limit counts as a failure.

    Args:
        catalog_name: The ``CROSSMATCH_CATALOGS`` entry name.
        url: The copy to probe.
    """
    catalog_config = next(
        (cat for cat in settings.CROSSMATCH_CATALOGS if cat['name'] == catalog_name),
        None,
    )
    if catalog_config is None or url not in catalog_urls(catalog_config):
        logger.info(
            'Skipping probe of an unconfigured catalog URL',
            catalog=catalog_name,
            url=url,
        )
        return
    state = DatabaseUrlState()
    started_at = state.now()
    try:
        probe_url(catalog_config, url)
    except SoftTimeLimitExceeded:
        logger.warning(
            'Catalog URL probe ran out of time', catalog=catalog_name, url=url
        )
        state.record_failure(catalog_config, url, 'probe_time_limit')
        return
    except Exception as exc:  # noqa: BLE001 -- a failed probe is an outcome
        logger.info(
            'Catalog URL probe failed', catalog=catalog_name, url=url, error=str(exc)
        )
        state.record_failure(catalog_config, url, 'probe_failed')
        return
    logger.info('Catalog URL probe succeeded', catalog=catalog_name, url=url)
    state.record_probe_success(catalog_config, url, started_at)
