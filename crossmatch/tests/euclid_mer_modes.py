"""The catalog list as a cluster with the Euclid DR1 MER Mode catalogs switched on."""

from tests.switched_catalogs import catalogs_switched_on

DEEP_MODE = "EUCLID_DR1_MER_DEEP_MODE"
WIDE_MODE = "EUCLID_DR1_MER_WIDE_MODE"


def catalogs_with_euclid_mer_modes() -> list[dict]:
    """``CROSSMATCH_CATALOGS`` with both Euclid DR1 MER Mode catalogs switched on.

    The Euclid DR1 MER Deep and Wide catalogs are on by default, so the list
    holds all four Euclid catalogs.

    Returns:
        The configured catalog entries, as a fresh copy.
    """
    return catalogs_switched_on(DEEP_MODE, WIDE_MODE)
