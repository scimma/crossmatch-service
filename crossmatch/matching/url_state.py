"""Shared health state of each catalog's URLs, for failover between copies.

A catalog may be served from several identical copies (``hats_urls``). The
database state decides the order a batch tries them in, keeps each copy's
outage clock, marks a copy long-failed once it has been failing longer than
``CROSSMATCH_CATALOG_LONG_FAILED_SECONDS``, and moves the current copy when
another one serves. The service stays on whichever copy works: a recovered
copy never takes over from a working current one.

``InMemoryUrlState`` follows the same order rules without reading or writing
anything, for callers that must leave the shared state alone (the replay tool,
and tests of the compute step).
"""

from collections.abc import Callable
from datetime import datetime, timedelta

from django.conf import settings
from django.db import transaction
from django.utils import timezone

from core.log import get_logger
from core.models import CatalogUrlHealth

logger = get_logger(__name__)

# A row for a URL that is no longer configured is kept while workers with an
# older URL list may still be running, and deleted once it has gone this long
# without a write.
_UNCONFIGURED_ROW_GRACE = timedelta(days=1)


def catalog_urls(catalog_config: dict) -> list[str]:
    """The catalog's configured URLs, in preference order.

    Args:
        catalog_config: The catalog's ``CROSSMATCH_CATALOGS`` entry.

    Returns:
        ``hats_urls``, or the single ``hats_url`` for an entry without a list.
    """
    return list(catalog_config.get('hats_urls') or [catalog_config['hats_url']])


def _is_failing(row) -> bool:
    """Whether a URL is in a failure period, long-failed or not."""
    return bool(row.failing_since or row.long_failed)


class InMemoryUrlState:
    """URL order without shared state: the configured order, nothing recorded."""

    def attempt_order(self, catalog_config: dict) -> list[str]:
        """The configured URLs in list order.

        Args:
            catalog_config: The catalog's ``CROSSMATCH_CATALOGS`` entry.

        Returns:
            The URLs to try, first-listed first.
        """
        return catalog_urls(catalog_config)

    def current_url(self, catalog_config: dict) -> str:
        """The first-listed URL.

        Args:
            catalog_config: The catalog's ``CROSSMATCH_CATALOGS`` entry.

        Returns:
            The URL treated as current.
        """
        return catalog_urls(catalog_config)[0]

    def record_read_success(self, catalog_config: dict, url: str) -> None:
        """Ignore a read success."""

    def record_failure(self, catalog_config: dict, url: str, reason: str) -> None:
        """Ignore a failure."""

    def record_copy_mismatch(self, catalog_config: dict, url: str) -> None:
        """Ignore a copy mismatch."""


class DatabaseUrlState:
    """URL health shared by every worker through the ``catalog_url_health`` table.

    Each change is a short transaction that locks the catalog's rows, re-reads
    them and writes, so two workers acting on one catalog at once see each
    other's switch instead of switching twice. No lock is held across a read.

    Args:
        now: Returns the current time; defaults to ``timezone.now``.
    """

    def __init__(self, now: Callable[[], datetime] = timezone.now):
        self._now = now

    def attempt_order(self, catalog_config: dict) -> list[str]:
        """The order a batch tries the catalog's URLs in.

        The current URL first when it is not failing, then the other URLs that
        are not long-failed in list order, and last a current URL that is
        failing. Long-failed URLs are never tried.

        Args:
            catalog_config: The catalog's ``CROSSMATCH_CATALOGS`` entry.

        Returns:
            The URLs to try; empty when every URL is long-failed.
        """
        rows = self._reconcile(catalog_config)
        current = next(row for row in rows if row.is_current)
        order = [] if _is_failing(current) else [current.url]
        order += [row.url for row in rows if row is not current and not row.long_failed]
        if current.failing_since and not current.long_failed:
            order.append(current.url)
        return order

    def current_url(self, catalog_config: dict) -> str:
        """The catalog's current URL, whether or not it is failing.

        Args:
            catalog_config: The catalog's ``CROSSMATCH_CATALOGS`` entry.

        Returns:
            The URL marked current.
        """
        return next(
            row.url for row in self._reconcile(catalog_config) if row.is_current
        )

    def failing_urls(self, catalog_config: dict) -> list[str]:
        """The catalog's URLs that are in a failure period, long-failed or not.

        Args:
            catalog_config: The catalog's ``CROSSMATCH_CATALOGS`` entry.

        Returns:
            The URLs to probe, in list order.
        """
        return [row.url for row in self._reconcile(catalog_config) if _is_failing(row)]

    def record_read_success(self, catalog_config: dict, url: str) -> None:
        """A batch read from ``url`` worked: end its outage and make it current.

        Args:
            catalog_config: The catalog's ``CROSSMATCH_CATALOGS`` entry.
            url: The URL that served the read.
        """
        with transaction.atomic():
            rows = self._locked(catalog_config)
            row = self._recover(catalog_config, rows, url)
            if row is not None and not row.is_current:
                self._switch(catalog_config, rows, row)

    def record_probe_success(self, catalog_config: dict, url: str) -> None:
        """A probe of ``url`` worked: end its outage, never failing back.

        The URL becomes current only when the current URL is itself failing or
        long-failed, so a recovered copy never takes over from a working one.

        Args:
            catalog_config: The catalog's ``CROSSMATCH_CATALOGS`` entry.
            url: The probed URL.
        """
        with transaction.atomic():
            rows = self._locked(catalog_config)
            row = self._recover(catalog_config, rows, url)
            if row is None or row.is_current:
                return
            current = next((r for r in rows if r.is_current), None)
            if current is None or _is_failing(current):
                self._switch(catalog_config, rows, row)

    def record_failure(self, catalog_config: dict, url: str, reason: str) -> None:
        """``url`` failed: start its outage clock, and mark it long-failed once due.

        Args:
            catalog_config: The catalog's ``CROSSMATCH_CATALOGS`` entry.
            url: The URL that failed.
            reason: Why, for the log and the record (e.g. ``'time_limit'``).
        """
        now = self._now()
        with transaction.atomic():
            row = self._row(self._locked(catalog_config), url)
            if row is None:
                return
            if row.failing_since is None:
                row.failing_since = now
            row.last_failure_reason = reason
            threshold = settings.CROSSMATCH_CATALOG_LONG_FAILED_SECONDS
            if (
                not row.long_failed
                and (now - row.failing_since).total_seconds() > threshold
            ):
                row.long_failed = True
                logger.warning(
                    'Catalog URL long-failed; batches stop trying it',
                    catalog=catalog_config['name'],
                    url=url,
                    failing_since=row.failing_since.isoformat(),
                    reason=reason,
                )
            row.save()

    def record_copy_mismatch(self, catalog_config: dict, url: str) -> None:
        """``url`` served a catalog that does not match the configured one.

        Args:
            catalog_config: The catalog's ``CROSSMATCH_CATALOGS`` entry.
            url: The mismatched copy.
        """
        with transaction.atomic():
            row = self._row(self._locked(catalog_config), url)
            if row is not None:
                row.last_mismatch_at = self._now()
                row.save()

    def _reconcile(self, catalog_config: dict) -> list:
        """Make sure the catalog's configured URLs have rows and one is current.

        Creates a row for each configured URL (a row created by another worker
        at the same moment is taken as it is). Under the row lock, it makes the
        first-listed URL current when no configured URL is. During a rolling
        change of the URL list, workers with different lists share these rows,
        so a row for a URL this worker does not list is left alone unless it
        has gone a day without a write.

        Args:
            catalog_config: The catalog's ``CROSSMATCH_CATALOGS`` entry.

        Returns:
            The catalog's rows in configured order.
        """
        name = catalog_config['name']
        urls = catalog_urls(catalog_config)
        for url in urls:
            CatalogUrlHealth.objects.get_or_create(catalog=name, url=url)
        with transaction.atomic():
            rows = self._locked(catalog_config)
            cutoff = self._now() - _UNCONFIGURED_ROW_GRACE
            stale = [
                row.pk
                for row in rows
                if row.url not in urls and row.updated_at < cutoff
            ]
            if stale:
                CatalogUrlHealth.objects.filter(pk__in=stale).delete()
            by_url = {row.url: row for row in rows}
            for url in urls:
                if url not in by_url:
                    by_url[url], _ = CatalogUrlHealth.objects.get_or_create(
                        catalog=name, url=url
                    )
            ordered = [by_url[url] for url in urls]
            if not any(row.is_current for row in ordered):
                for row in rows:
                    if row.is_current and row.pk not in stale:
                        row.is_current = False
                        row.save(update_fields=['is_current', 'updated_at'])
                ordered[0].is_current = True
                ordered[0].save(update_fields=['is_current', 'updated_at'])
            return ordered

    def _locked(self, catalog_config: dict) -> list:
        """The catalog's rows, locked for the rest of the transaction."""
        return list(
            CatalogUrlHealth.objects.select_for_update().filter(
                catalog=catalog_config['name']
            )
        )

    @staticmethod
    def _row(rows: list, url: str):
        return next((row for row in rows if row.url == url), None)

    def _recover(self, catalog_config: dict, rows: list, url: str):
        """End ``url``'s failure period, logging a recovery from long-failed."""
        row = self._row(rows, url)
        if row is None:
            return None
        if _is_failing(row):
            if row.long_failed:
                logger.info(
                    'Catalog URL recovered from long-failed',
                    catalog=catalog_config['name'],
                    url=url,
                )
            row.failing_since = None
            row.long_failed = False
            row.save()
        return row

    def _switch(self, catalog_config: dict, rows: list, row) -> None:
        """Make ``row`` the current URL and log the switch."""
        previous = next((r for r in rows if r.is_current), None)
        if previous is not None:
            previous.is_current = False
            previous.save()
        row.is_current = True
        row.became_current_at = self._now()
        row.save()
        logger.warning(
            'Catalog switched to another URL',
            catalog=catalog_config['name'],
            from_url=previous.url if previous is not None else None,
            to_url=row.url,
            reason=previous.last_failure_reason if previous is not None else None,
        )
