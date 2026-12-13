"""The catalog list as a cluster that switches on off-by-default catalogs builds it.

Some catalogs (Gaia DR4, Roman RAPID Rally) are off by default, so the in-process
settings never contain them. Tests of the surfaces that read
``CROSSMATCH_CATALOGS`` live use these lists with ``override_settings`` to see a
switched-on catalog exactly as ``project/settings.py`` builds it: settings are
imported in a subprocess with the switch set.
"""

import functools
import json
import os
import subprocess
import sys
from pathlib import Path

APP_ROOT = Path(__file__).resolve().parent.parent


@functools.cache
def _catalogs_json(prefix: str) -> str:
    env = {k: v for k, v in os.environ.items() if not k.startswith(f'{prefix}_')}
    env[f'{prefix}_ENABLED'] = 'true'
    result = subprocess.run(
        [
            sys.executable,
            '-c',
            'import json, project.settings as s; '
            'print(json.dumps(s.CROSSMATCH_CATALOGS))',
        ],
        cwd=APP_ROOT,
        env=env,
        capture_output=True,
        text=True,
        check=True,
    )
    return result.stdout


def catalogs_switched_on(prefix: str) -> list[dict]:
    """``CROSSMATCH_CATALOGS`` with ``<prefix>_ENABLED=true``, as a fresh copy.

    Other ``<prefix>_*`` variables are cleared, so the catalog takes its defaults.

    Args:
        prefix: The switch's environment prefix, for example ``'GAIA_DR4'``.

    Returns:
        The configured catalog entries, the switched-on catalog included.
    """
    return json.loads(_catalogs_json(prefix))
