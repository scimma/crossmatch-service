"""The catalog list as a cluster with Roman RAPID Rally switched on configures it."""

from tests.switched_catalogs import catalogs_switched_on


def catalogs_with_roman_rapid_rally() -> list[dict]:
    """``CROSSMATCH_CATALOGS`` with ``ROMAN_RAPID_RALLY_ENABLED=true``, as a fresh copy.

    Returns:
        The configured catalog entries, Roman RAPID Rally included.
    """
    return catalogs_switched_on('ROMAN_RAPID_RALLY')
