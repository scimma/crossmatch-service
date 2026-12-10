"""The catalog list as a cluster with Gaia DR4 switched on configures it.

Gaia DR4 is off by default, so the in-process settings never contain it. Tests
of the surfaces that read ``CROSSMATCH_CATALOGS`` live use this list with
``override_settings`` to see DR4 exactly as ``project/settings.py`` builds it.
"""

import functools
import json
import os
import subprocess
import sys
from pathlib import Path

APP_ROOT = Path(__file__).resolve().parent.parent


@functools.cache
def _catalogs_json() -> str:
    env = {k: v for k, v in os.environ.items() if not k.startswith('GAIA_DR4_')}
    env['GAIA_DR4_ENABLED'] = 'true'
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


def catalogs_with_gaia_dr4() -> list[dict]:
    """``CROSSMATCH_CATALOGS`` with ``GAIA_DR4_ENABLED=true``, as a fresh copy.

    Returns:
        The configured catalog entries, Gaia DR4 included.
    """
    return json.loads(_catalogs_json())
