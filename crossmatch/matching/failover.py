"""Read a catalog from whichever of its copies answers.

A catalog may list several identical copies (``hats_urls``). One read tries
them in the order the URL state gives, records each outcome there, and returns
the result with the catalog config of the copy that served it, so the caller
can take the footprint map from the same copy.

- A transient failure whose retries ran out (``_read_with_retry`` in
  ``matching/catalog.py``) moves on to the next copy.
- "Catalogs do not overlap" is a served read: the copy answered.
- A deterministic error (a missing or colliding column, version skew) fails
  loud on the current copy, as before. On a fallback it is a copy mismatch,
  raised as :class:`CatalogCopyMismatch` so the caller skips the catalog.
- A batch soft time limit is recorded against the copy being read and always
  re-raised as itself, so the batch reverts and the retried batch starts on
  another copy.
"""

import time
from collections.abc import Callable

from celery.exceptions import SoftTimeLimitExceeded

from core.log import get_logger
from matching.catalog import is_transient_read_error

logger = get_logger(__name__)


class CatalogCopyMismatch(RuntimeError):
    """A fallback copy of a catalog does not match the configured catalog."""


class CatalogUrlsUnavailable(RuntimeError):
    """No copy of a catalog could be read: each failed or is long-failed."""


def is_no_overlap(exc: BaseException) -> bool:
    """True if ``exc`` is lsdb's "Catalogs do not overlap": the catalog was read.

    Args:
        exc: The exception a catalog read raised.

    Returns:
        Whether the batch's footprint simply misses the catalog's.
    """
    return isinstance(exc, RuntimeError) and 'Catalogs do not overlap' in str(exc)


def read_with_failover(catalog_config: dict, url_state, read: Callable[[dict], object]):
    """Read a catalog, failing over between its copies.

    Args:
        catalog_config: The catalog's ``CROSSMATCH_CATALOGS`` entry.
        url_state: The URL state (``matching.url_state``) that orders the
            copies and records outcomes.
        read: Reads one copy; called with the catalog config whose
            ``hats_url`` is that copy.

    Returns:
        ``(result, served_config)``: what ``read`` returned and the config of
        the copy that served it.

    Raises:
        SoftTimeLimitExceeded: The batch ran out of time during a read.
        CatalogCopyMismatch: A fallback copy raised a deterministic error.
        CatalogUrlsUnavailable: Every copy tried failed, or none was usable.
        RuntimeError: "Catalogs do not overlap", from the copy that answered.
        Exception: A deterministic error from the current copy.
    """
    name = catalog_config['name']
    order = url_state.attempt_order(catalog_config)
    if not order:
        logger.warning(
            'Every catalog URL is long-failed; skipping the catalog', catalog=name
        )
        raise CatalogUrlsUnavailable(f'{name}: every configured URL is long-failed')
    # Decided once, before any read: another worker or the probe may switch the
    # current copy while this batch is reading.
    current = url_state.current_url(catalog_config)

    last_error = None
    for url in order:
        served = {**catalog_config, 'hats_url': url}
        started = time.monotonic()
        read_started_at = url_state.now()
        try:
            result = read(served)
        except SoftTimeLimitExceeded:
            elapsed = round(time.monotonic() - started, 1)
            logger.warning(
                'Batch time limit cut off a catalog read',
                catalog=name,
                url=url,
                read_seconds=elapsed,
            )
            try:
                url_state.record_failure(catalog_config, url, 'time_limit')
            except Exception:  # noqa: BLE001 -- the time limit must still propagate
                logger.exception(
                    'Could not record the cut-off catalog read', catalog=name, url=url
                )
            raise
        except Exception as exc:
            if is_no_overlap(exc):
                # lsdb raises this from the catalog's cached structure without
                # contacting the host, so it says nothing about the copy's health.
                raise
            if is_transient_read_error(exc):
                url_state.record_failure(catalog_config, url, 'retries_exhausted')
                logger.warning(
                    'Catalog URL failed; trying the next copy',
                    catalog=name,
                    url=url,
                    error=str(exc),
                )
                last_error = exc
                continue
            if url == current:
                raise
            url_state.record_copy_mismatch(catalog_config, url)
            logger.error(
                'Catalog copy does not match the configured catalog; skipping it',
                catalog=name,
                url=url,
                error=str(exc),
            )
            raise CatalogCopyMismatch(
                f'{name}: copy at {url} does not match: {exc}'
            ) from exc
        url_state.record_read_success(catalog_config, url, read_started_at)
        logger.info('Catalog read served', catalog=name, url=url)
        return result, served

    raise CatalogUrlsUnavailable(
        f'{name}: no configured URL could be read ({last_error})'
    ) from last_error
