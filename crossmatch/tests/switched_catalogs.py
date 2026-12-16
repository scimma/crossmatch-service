"""The catalog list as a cluster that switches on off-by-default catalogs builds it.

Some catalogs (Gaia DR4, Roman RAPID Rally, the Euclid DR1 MER Mode catalogs) are
off by default, so the in-process settings never contain them. Tests of the
surfaces that read ``CROSSMATCH_CATALOGS`` live use these lists with
``override_settings`` to see a switched-on catalog exactly as
``project/settings.py`` builds it: settings are imported in a subprocess with the
switch set.
"""

import functools
import json
import os
import subprocess
import sys
from pathlib import Path

APP_ROOT = Path(__file__).resolve().parent.parent


@functools.cache
def _catalogs_json(prefixes: tuple[str, ...]) -> str:
    env = {
        k: v
        for k, v in os.environ.items()
        if not any(k.startswith(f"{prefix}_") for prefix in prefixes)
    }
    for prefix in prefixes:
        env[f"{prefix}_ENABLED"] = "true"
    result = subprocess.run(
        [
            sys.executable,
            "-c",
            "import json, project.settings as s; "
            "print(json.dumps(s.CROSSMATCH_CATALOGS))",
        ],
        cwd=APP_ROOT,
        env=env,
        capture_output=True,
        text=True,
        check=True,
    )
    return result.stdout


def catalogs_switched_on(*prefixes: str) -> list[dict]:
    """``CROSSMATCH_CATALOGS`` with ``<prefix>_ENABLED=true`` for each prefix.

    Other ``<prefix>_*`` variables are cleared, so each catalog takes its defaults.

    Args:
        *prefixes: The switches' environment prefixes, for example ``'GAIA_DR4'``.

    Returns:
        A fresh copy of the configured catalog entries, the switched-on catalogs
        included.
    """
    return json.loads(_catalogs_json(prefixes))
