"""The catalog list as a cluster with Gaia DR4 switched on configures it."""

from tests.switched_catalogs import catalogs_switched_on


def catalogs_with_gaia_dr4() -> list[dict]:
    """``CROSSMATCH_CATALOGS`` with ``GAIA_DR4_ENABLED=true``, as a fresh copy.

    Returns:
        The configured catalog entries, Gaia DR4 included.
    """
    return catalogs_switched_on("GAIA_DR4")
