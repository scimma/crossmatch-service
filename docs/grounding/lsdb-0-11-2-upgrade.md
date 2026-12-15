# Grounding dossier: lsdb 0.11.0 -> 0.11.2, hats 0.11.0 -> 0.11.2, nested-pandas 0.7.2 -> 0.7.3 (pyarrow 24.0.0 -> >=26)

> **Superseded, not carried out.** The LSDB 0.11.2 upgrade was retargeted to LSDB 0.12.0 before release; the plan it grounded is `docs/plans/2026-11-13-1345-chore-lsdb-0-11-2-upgrade-plan.md`; see `docs/plans/2026-12-07-0936-chore-lsdb-0-12-upgrade-plan.md` and scimma/crossmatch-service#134. Kept as a historical record.

Repo: crossmatch-service (this repo; read-only; nothing edited).
Paths relative to repo root. Quotes verbatim; line numbers checked by grep or sed.

## 1. Pin sites

crossmatch/requirements.base.txt:23 `lsdb==0.11.0`
crossmatch/requirements.base.txt:24-30 (comment)
> # hats and nested-pandas move with lsdb and are pinned explicitly: lsdb 0.11.0
> # requires hats>=0.11.0,<0.12 and nested-pandas>=0.7.0,<0.8. Both of those
> # require pandas>=3, so pandas moves with them. ...
crossmatch/requirements.base.txt:31 `hats==0.11.0`
crossmatch/requirements.base.txt:32 `nested-pandas==0.7.2`
crossmatch/requirements.base.txt:35 `pandas==3.0.6`
crossmatch/requirements.base.txt:37 `dask[complete]==2026.1.2`
pyarrow: no line in requirements.base.txt.

crossmatch/requirements.lock:1-5 (header)
> #    pip-compile --output-file=requirements.lock --strip-extras requirements.base.txt
crossmatch/requirements.lock:205 `hats==0.11.0`
crossmatch/requirements.lock:253 `lsdb==0.11.0`
crossmatch/requirements.lock:270 `nested-pandas==0.7.2`
crossmatch/requirements.lock:317 `pandas==3.0.6`
crossmatch/requirements.lock:366-371 `pyarrow==24.0.0` with `# via` dask, db-dtypes, hats, lsdb, nested-pandas

docker/docker-compose.yaml:482 `EXTRA_PIP_PACKAGES: "lsdb==0.11.0 hats==0.11.0 nested-pandas==0.7.2 numpy==2.4.2 pandas==3.0.6 s3fs"`
docker/docker-compose.yaml:501 same string (conventions doc names these as dask-scheduler and dask-worker; dask-scheduler service begins :468).
No pyarrow pin in docker-compose.yaml.

docker/Dockerfile:3-7 (comment)
> # is what guarantees hats==0.10.4 et al. across rebuilds. Regenerate the lock
> COPY ./requirements.lock /requirements.txt
(stale: names hats==0.10.4)

.github/workflows/lock-drift.yml:7-8 (comment, stale)
> # notably hats==0.10.4, which lsdb 0.10.4 requires (hats>=0.10.4,<0.11) but
.github/workflows/lock-drift.yml:50 `run: pip install "pip<26.2" pip-tools`
.github/workflows/lock-drift.yml:52-55 `pip-compile --quiet --strip-extras --output-file=requirements.lock requirements.base.txt`
.github/workflows/lock-drift.yml:58-64 fails on `git diff --exit-code requirements.lock`

## 2. Version-skew guard: crossmatch/core/dask.py

:50-60 `_VERSION_CHECK_PACKAGES = (` python, distributed, dask, msgpack, cloudpickle, toolz, tornado, numpy, pandas `)`
:62-68 (comment) "Packages that sit ABOVE the Dask serialization boundary and are therefore NOT reported by distributed.versions / client.get_versions() ... so the workers are queried directly with client.run."
:69 `_OFF_BOUNDARY_PACKAGES = ('lsdb', 'hats')`
:71-74 (comment) "Recorded (not compared) in a replay snapshot's run context: the off-boundary packages plus nested-pandas, which moves with lsdb."
:74 `_CONTEXT_PACKAGES = ('lsdb', 'hats', 'nested_pandas')`
:267 `def _check_versions(client):`
:307 `def _package_versions_local():` (import failure maps to None)
:317 `def _check_off_boundary_versions(client):` (queries each worker with client.run)
:359 `return _import_versions(_CONTEXT_PACKAGES)`

## 3. pyarrow / arrow use

Grep for pyarrow / arrow / ArrowDtype / dtype_backend in non-test .py files:
crossmatch/tasks/crossmatch.py:609 `    # Convert UUID objects to strings so PyArrow can serialize them`
crossmatch/tasks/crossmatch.py:610 `    alerts_df['uuid'] = alerts_df['uuid'].astype(str)`
scripts/dump_catalog_columns.py:12 `    pip install pyarrow 'fsspec[http]' s3fs`
scripts/dump_catalog_columns.py:30 `import pyarrow.parquet as pq`
scripts/dump_catalog_columns.py:122 `"| # | Column | Arrow dtype |",`
No hits in crossmatch/matching/payload.py or crossmatch/matching/catalog.py.

lsdb / hats / mocpy imports (non-test):
crossmatch/matching/catalog.py:5 `import lsdb`; :9 `from hats.io.skymap import read_skymap`; :10 `from mocpy import MOC`
crossmatch/tasks/crossmatch.py:8 `import lsdb`

## 4. Skymap coverage map: crossmatch/matching/catalog.py

:117-119 (comment) "Coverage maps built from a catalog's skymap: {catalog_name: (hc_structure, moc)}."
:120 `_skymap_moc_cache = {}`
:204 `def catalog_moc(catalog_config):`
:225-233
> moc = structure.moc
> if moc is None:
>     ...
>         moc = _skymap_moc(structure, name)
> if moc is None:
>     raise CatalogCoverageUnavailable(
>         f"{catalog_config['name']}: HATS catalog has no coverage map (moc) "
:241 `def _skymap_moc(structure, catalog_name: str) -> MOC | None:`
:256 `            counts = np.asarray(read_skymap(structure, None))`
:260-263 `except Exception as exc:  # noqa: BLE001 -- retried, then coverage unavailable`
:267-273
> pixels = np.nonzero(counts > 0)[0]
> order = int(round(np.log(len(counts) / 12) / np.log(4)))
> return MOC.from_healpix_cells(
Grep for "Validate column" in crossmatch/ .py: no hits. docs/ and CHANGELOG not searched for that phrase.

## 5. Upgrade conventions

### docs/solutions/conventions/dependency-pin-upgrade-pattern-2026-05-12.md
Guidance item 1 (from :28): "Know the four pin sites and update them atomically." ... "**The runtime image is built from this file** — `docker/Dockerfile` installs `requirements.lock`, not `requirements.base.txt` — and a lock that drifts from the base file fails a dedicated lock-drift CI check"
Guidance item 2: "`_check_off_boundary_versions`, added in the 0.10.4 upgrade — queries each worker's `lsdb`/`hats` version via `client.run` and fails fast on skew."
Guidance item 3, step 5: "This is the only verification surface that exercises the full round-trip including any packages outside the fail-fast scope."
Guidance item 3, step 6: "**Before PROD, replay historical alerts on DEV** (`docs/runbooks/crossmatch-replay.md`)."
Guidance item 4: "**It treats existing lock pins as preferences, so a transitive package that caps the moved package fails resolution.**" "Do not reach for a blanket `--upgrade`: it moves the whole transitive tree" "Record the forced transitive move in the CHANGELOG and the PR, because the base file does not show it."
Guidance item 5: "The two `lsdb` call sites today are `crossmatch/matching/catalog.py` (`lsdb.open_catalog`) and `crossmatch/tasks/crossmatch.py` (`lsdb.from_dataframe`)."
0.11.0 example (~:101-106): "lsdb 0.11.0 requires hats 0.11 and nested-pandas 0.7, and both require `pandas>=3` ... After the base pins moved, a plain recompile failed with `ResolutionImpossible`: the locked `db-dtypes==1.6.0`, which comes in through `pittgoogle-client`, declares `pandas<3.0.0`. ... The lock diff was exactly five packages ... numpy, pyarrow and dask did not move."

### docs/solutions/conventions/lockstep-dask-cluster-aligned-upgrade-rollout.md (Guidance from :65)
> **(1) Bump BOTH image tags in lockstep.** ... `apps/crossmatch-service/values-<env>.yaml` → `common.image.tag`; `apps/dask/values-<env>.yaml` → `image.tag`
> **(2) Roll the DASK CLUSTER FIRST, then the app.**
> **(3) Bracket the DEV rollout with replays before promoting to PROD.**
DEV: "A push bumps both DEV tags at once and ArgoCD auto-syncs each Application on its own; the app can roll ahead of the cluster."

## 6. Replay runbook: docs/runbooks/crossmatch-replay.md
:24-25 "- **Never run `replay_run` on PROD.** It would put load on the PROD Dask cluster."
:55 `## 2. Baseline replay on DEV (before the rollout)`
:68-70 "It refuses if the scheduler address is unset, if any compared package drifts (including lsdb and hats), or if the image tag is unknown."
:72-73 "A replay of about 2,000 alerts takes a few minutes, like a production batch."
:80-82 "**Wait until the celery-worker pod is running and its startup check logged `Dask cluster verified`**. A replay started mid-rollout refuses on version drift."

## 7. Previous plan: docs/plans/2026-09-24-1207-chore-lsdb-0-11-upgrade-plan.md
:44 "**Move only the dependencies lsdb 0.11 forces.** numpy, pyarrow and dask/distributed stay pinned unless tests or the replay show a problem ... Bumping dask is a documented escalation, not a default."
:95 (R7) "A baseline snapshot is taken on DEV at 0.13.1 before either DEV image tag moves, and a candidate snapshot is taken ... after the celery worker logs `Dask cluster verified`"
:109 (AE3) "Given lsdb 0.11.1 is released after the DEV rollout but before PROD promotion, ..."
:128 "numpy 2.4.2 satisfies pandas 3 (`>=1.26`) and hats 0.11 (`>=2.3,<3`); pyarrow 24.0.0 satisfies all declared requirements."
:153 "dask 2026.1.2 declares `pandas>=2.0` and `pyarrow>=16`."
:161 (KTD1) "**Exact pins: lsdb 0.11.0, hats 0.11.0, nested-pandas 0.7.2, pandas 3.0.6; db-dtypes 1.6.0 -> 1.7.1 transitively.** ... numpy, pyarrow and dask/distributed do not move"
:297-305 Rollout Contract, step 3: "**Release (R10):** move `[Unreleased]` to `[0.14.0]`, merge, tag `v0.14.0`"; step 7: "**Patch (R10):** if lsdb 0.11.x ships before step 6, re-pin in a patch release and redo steps 3-6"
:309-316 Verification row: "Lock resolves and drift is clean | ... produces the five-line lock diff; lock-drift CI passes"
Outcome in repo: CHANGELOG.md:118 `## [0.14.0] - 2026-09-25`; the conventions doc's 0.11.0 example cites "scimma/crossmatch-service#112, 2026-09-24".
Outside repo, the agent's auto-memory index: "lsdb 0.11 / pandas 3 (v0.14.0) LIVE DEV+PROD -- 2026-09-25 ... watch first real PROD batch when Rubin resumes".

## 8. CHANGELOG.md
:15 `## [Unreleased]`
:16 (blank) -- [Unreleased] section is empty; :17 is `## [0.19.0] - 2026-11-13`.
:122 (0.14.0 entry): "- Upgrade LSDB from 0.10.4 to 0.11.0, which moves hats to 0.11.0, nested-pandas to 0.7.2, and pandas from 2.3.3 to 3.0.6 ... db-dtypes moves transitively from 1.6.0 to 1.7.1. numpy, pyarrow and dask are unchanged. The app and the Dask cluster must run the same image; validate with the replay before promoting to PROD"

## 9. Not found in repo
- No reference to lsdb 0.11.1/0.11.2, hats 0.11.2, nested-pandas 0.7.3 or pyarrow >=26 outside the pins above and the previous plan's AE3 (:109).
- No "Validate column" phrase in crossmatch/ .py files.
