# Grounding dossier: LSDB stack upgrade to 0.12.x

Main: crossmatch-service (this repo)
Sibling (read only): ../crossmatch-service-wt-lsdb0112 (chore/lsdb-0-11-2-upgrade)

## 1. Existing artifacts
- No file in either repo mentions lsdb 0.12 or nested-pandas 0.8.
- Prior LSDB plans: docs/plans/2026-05-12-001-refactor-lsdb-upgrade-0-9-0-plan.md, docs/plans/2026-08-11-001-chore-lsdb-0-10-upgrade-plan.md, docs/plans/2026-09-24-1207-chore-lsdb-0-11-upgrade-plan.md, docs/plans/2026-11-13-1345-chore-lsdb-0-11-2-upgrade-plan.md (untracked).
- Convention: docs/solutions/conventions/dependency-pin-upgrade-pattern-2026-05-12.md. Runbook: docs/runbooks/crossmatch-replay.md.

## 2. Pin sites (main)

crossmatch/requirements.base.txt:23-32
```
lsdb==0.11.0
# hats and nested-pandas move with lsdb and are pinned explicitly: lsdb 0.11.0
# requires hats>=0.11.0,<0.12 and nested-pandas>=0.7.0,<0.8. Both of those
# require pandas>=3, so pandas moves with them. ...
hats==0.11.0
nested-pandas==0.7.2
```
numpy==2.4.2 (:34) and pandas==3.0.6 (:35) are also direct. No direct pyarrow pin.

crossmatch/requirements.lock (the image installs this file): :205 `hats==0.11.0`; :253 `lsdb==0.11.0`; :270 `nested-pandas==0.7.2`; :366 `pyarrow==24.0.0`.

docker/docker-compose.yaml:482 (dask-scheduler) and :501 (dask-worker)
```
EXTRA_PIP_PACKAGES: "lsdb==0.11.0 hats==0.11.0 nested-pandas==0.7.2 numpy==2.4.2 pandas==3.0.6 s3fs"
```

docker/Dockerfile:2-8 comment (stale on main)
```
# is what guarantees hats==0.10.4 et al. across rebuilds. Regenerate the lock
```

.github/workflows/lock-drift.yml:7-8 comment (stale on main)
```
# notably hats==0.10.4, which lsdb 0.10.4 requires (hats>=0.10.4,<0.11) but
```
The job fails when requirements.lock differs from `pip-compile --strip-extras --output-file=requirements.lock requirements.base.txt`. No CI job matches pyarrow. test.yml:9-12 says the test job reuses the built app image rather than reinstalling the lsdb/hats tree.

## 3. Dask version-skew guard (crossmatch/core/dask.py)

:50-60 `_VERSION_CHECK_PACKAGES = ('python', 'distributed', 'dask', 'msgpack', 'cloudpickle', 'toolz', 'tornado', 'numpy', 'pandas')`

:63-69
```
# reported by distributed.versions / client.get_versions() — so _check_versions
# is blind to them. lsdb (and its hats dependency) drive the crossmatch
# (de)serialization executed on the workers; an app/cluster skew here corrupts
# results silently ...
_OFF_BOUNDARY_PACKAGES = ('lsdb', 'hats')
```
:71-74 `_CONTEXT_PACKAGES = ('lsdb', 'hats', 'nested_pandas')` ("Recorded (not compared) in a replay snapshot's run context").

:317-345 `_check_off_boundary_versions` runs `client.run(_package_versions_local)`; drift on `client_missing or no_workers or worker_skew`. pyarrow and nested-pandas are in neither compared tuple.

## 4. lsdb / hats call sites and private APIs

crossmatch/matching/catalog.py
- :10 `from hats.io.skymap import read_skymap`
- :11 `from lsdb.loaders.hats.read_hats import _read_dataset`   <-- private API

catalog.py:148-170 `_open_catalog`
```python
    url = catalog_config['hats_url']
    if not catalog_config.get('skip_point_map'):
        return lsdb.open_catalog(url, columns=columns)
    return _read_dataset(hats.read_hats(url, read_moc=False), columns=columns)
```
:151-158 docstring: "``lsdb.open_catalog`` offers no way to skip the point map, so this does what it does (``hats.read_hats`` then ``_read_dataset``) with ``read_moc=False``."

catalog.py:196-198: "open_catalog with no `columns` loads only the catalog's *default* columns, so introspect the full schema with columns="all"." (`available = set(_open_catalog(catalog_config, "all").columns)`)

catalog.py:345-351 crossmatch: `alerts_catalog.crossmatch(catalog, n_neighbors=..., radius_arcsec=settings.CROSSMATCH_RADIUS_ARCSEC, suffixes=('_alert', '_catalog'), suffix_method='overlapping_columns')`. catalog.py:269 `_skymap_moc` uses `read_skymap`.

crossmatch/tasks/crossmatch.py:624-626
```python
alerts_catalog = lsdb.from_dataframe(
    clean_df, ra_column='ra_deg', dec_column='dec_deg'
)
```

## 5. HATS catalog URLs

crossmatch/project/settings.py:25-41
```
GAIA_HATS_URL = os.getenv('GAIA_HATS_URL', 's3://stpubdata/gaia/gaia_dr3/public/hats')
DES_HATS_URL = os.getenv('DES_HATS_URL', 's3://stpubdata/mast/public/des/hats/des_y6_gold')
DELVE_HATS_URL = os.getenv('DELVE_HATS_URL', 's3://stpubdata/mast/public/delve/hats/delve_dr3_gold')
SKYMAPPER_HATS_URL = os.getenv('SKYMAPPER_HATS_URL', 'https://data.lsdb.io/hats/skymapper_dr4')
EUCLID_DR1_MER_DEEP_HATS_URL = os.getenv(   # s3://nasa-irsa-euclid-dr1/.../mer_catalogue_deep_survey
EUCLID_DR1_MER_WIDE_HATS_URL = os.getenv(   # s3://nasa-irsa-euclid-dr1/.../mer_catalogue_wide_survey
```
Entries use `'hats_url'` at :129 gaia_dr3, :184 des_y6_gold, :223 delve_dr3_gold, :261 skymapper_dr4, :344 Euclid.

settings.py:261-267 (SkyMapper): comment "The collection's point_map.fits (HEALPix order 12, 1.6 GB) needs about ..." then `'skip_point_map': True,`. docker/.env.example:103-108 and docker/.env:86-88 repeat the defaults. CHANGELOG.md:21-22 records the SkyMapper URL move (2026-10-27) and the `skip_point_map` reason.

## 6. Sibling branch diff (main...chore/lsdb-0-11-2-upgrade)

Files: lock-drift.yml, requirements.base.txt, requirements.lock, docker/Dockerfile, docker/docker-compose.yaml. No change to core/dask.py or matching/.

requirements.base.txt: `-lsdb==0.11.0` / `+lsdb==0.11.2`; `-hats==0.11.0` / `+hats==0.11.2`; `-nested-pandas==0.7.2` / `+nested-pandas==0.7.3`; added comment "nested-pandas 0.7.3 also requires pyarrow>=26, which the lock resolves transitively."

requirements.lock pin lines: hats 0.11.0->0.11.2; lsdb 0.11.0->0.11.2; nested-pandas 0.7.2->0.7.3; pyarrow 24.0.0->26.0.1 (verified with git diff).

docker/docker-compose.yaml (both services): `EXTRA_PIP_PACKAGES: "lsdb==0.11.2 hats==0.11.2 nested-pandas==0.7.3 numpy==2.4.2 pandas==3.0.6 s3fs"`

Dockerfile comment now: "guarantees the exact hats, nested-pandas, pyarrow et al. across rebuilds." lock-drift.yml comment now version-neutral ("notably hats, which lsdb requires only within a range (for example hats>=0.11.2,<0.12)").

## 7. Convention, runbook, plan text (verbatim)
- dependency-pin-upgrade-pattern-2026-05-12.md:32 "**The runtime image is built from this file** — `docker/Dockerfile` installs `requirements.lock`, not `requirements.base.txt`"
- dependency-pin-upgrade-pattern-2026-05-12.md:38 "It does not cover `lsdb`/`hats`; a separate off-boundary check (`_check_off_boundary_versions`) does."
- dependency-pin-upgrade-pattern-2026-05-12.md:49 "a transitive package that caps the moved package fails resolution." ... "Do not reach for a blanket `--upgrade`"
- dependency-pin-upgrade-pattern-2026-05-12.md:103 "the locked `db-dtypes==1.6.0`, which comes in through `pittgoogle-client`, declares `pandas<3.0.0`... numpy, pyarrow and dask did not move."
- crossmatch-replay.md:3-4 "Validate a crossmatch stack change (an lsdb, hats, nested-pandas, pandas, numpy or dask upgrade) before PROD without live alerts."
- crossmatch-replay.md:24 "**Never run `replay_run` on PROD.** It would put load on the PROD Dask cluster."
- CLAUDE.md:125 "Add or upgrade a dependency without re-pinning every pin site and aligning the Dask cluster's Python/library versions"
- 0.11.2 plan :34-36 "pyarrow sits under every catalog read and is not covered by the startup version-skew guard"; :42 "**Version bump only; no new LSDB features.**"; :44 "**The replay gates PROD, as for 0.11.0.**"; :71 R2 "pyarrow moves to the version the resolver selects within `>=26`"; :116 "Whether dask 2026.1.2 and db-dtypes work correctly with pyarrow 26 is unverified until the suite and the replay run."; :141 KTD1 "Move only lsdb, hats and nested-pandas in `requirements.base.txt`; let pip-compile move pyarrow transitively."; :105-107 out of scope "Adopting CrossMatchStream, `lsdb.crossmatch`, outer crossmatch ... Adding pyarrow or nested-pandas to the startup version-skew guard."
- CHANGELOG.md:129 "Upgrade LSDB from 0.10.4 to 0.11.0 ... numpy, pyarrow and dask are unchanged."
- 2026-09-24-1207 plan :44 "**Move only the dependencies lsdb 0.11 forces.**"

## 8. Gaps
- No lsdb/hats/nested-pandas 0.12.x reference in either repo.
- Main has no direct pyarrow pin; its only version is requirements.lock:366.
- No CI job runs the replay or the live catalog check.
