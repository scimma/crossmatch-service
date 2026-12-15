---
title: "Transient data.lsdb.io read failures surface as a cryptic fsspec TypeError, or as FileNotFoundError for a file that exists"
date: 2026-07-10
last_updated: 2026-12-15
category: docs/solutions/integration-issues/
module: crossmatch/matching
problem_type: integration_issue
component: background_job
symptoms:
  - "`Crossmatch failed for catalog` logged for skymapper_dr4 / des_y6_gold, failing the crossmatch batch"
  - "`TypeError: can't concat ServerDisconnectedError to bytes` from fsspec/caching.py during matches.compute()"
  - "`TypeError: 'ServerDisconnectedError' object is not subscriptable` (same cause, different fsspec cache path)"
  - "`FileNotFoundError: https://data.lsdb.io/hats/.../Npix=<n>.parquet?columns=...` raised from matches.compute(), while a direct GET of that URL returns HTTP 200"
  - "Recurs intermittently across multiple HTTP-served catalogs and both workers; worse under high crossmatch throughput"
root_cause: missing_workflow_step
resolution_type: code_fix
severity: high
related_components: [tooling]
tags: [lsdb, hats, fsspec, aiohttp, serverdisconnected, filenotfounderror, retry, crossmatch]
---

# Transient data.lsdb.io read failures surface as a cryptic fsspec TypeError, or as FileNotFoundError for a file that exists

## Problem
The DES / DELVE / SkyMapper HATS catalogs were served over HTTP from
`data.lsdb.io` (Gaia DR3 was on S3; DES and DELVE have since moved there too).
SkyMapper DR4 is still on `data.lsdb.io`, and Gaia DR4 and Roman RAPID Rally are
served from `slac.data.lsdb.io` and `data.lsdb.io` (see their `*_HATS_URL`
defaults in `project/settings.py`). These hosts intermittently drop the
connection, or answer slowly (1.5-9 s per request), under a large batch's
concurrent parquet byte-range reads. The drop surfaces in one of two misleading
forms, neither of which looks like a network error:

- a `TypeError` from fsspec's cache-assembly arithmetic, or
- a `FileNotFoundError(url)` naming a parquet file that is actually present.

With no retry on the read (and, later, with `FileNotFoundError` missing from the
retry's signatures), a single transient blip on one catalog failed the entire
multi-catalog crossmatch batch, reverted every alert to INGESTED, re-dispatched,
and could loop with zero throughput.

## Symptoms
- `Crossmatch failed for catalog` for `skymapper_dr4` and `des_y6_gold` (not
  catalog-specific), on both workers, ~3/6h each, worse right after ingest
  resumed at full throughput.
- The traceback ends in `fsspec/caching.py` at `blocks[-1] += data.pop((start,
  stop))` with `TypeError: can't concat ServerDisconnectedError to bytes`, or in
  a sibling cache path with `TypeError: 'ServerDisconnectedError' object is not
  subscriptable`.
- The `FileNotFoundError` form: `Crossmatch failed for catalog
  catalog=des_y6_gold` immediately followed by `Crossmatch batch failed,
  reverting to INGESTED batch_size=100000`, on a ~2-3 minute cycle, never
  completing; the traceback names a `.../Norder=5/Dir=0/Npix=<n>.parquet?columns=...`
  URL (a different pixel each loop). `newest_match` (max
  `CatalogMatch.created_at`) stays frozen and Grafana shows no completed batches.

## What Didn't Work
- **Reading the `TypeError` literally.** The message and the top frame point at
  fsspec cache-assembly arithmetic, not at I/O — a red herring. The real error is
  `aiohttp.client_exceptions.ServerDisconnectedError`, which fsspec's parquet
  range cache stored *as the range's data* (instead of bytes) after the fetch
  failed, then blindly concatenated/subscripted later. You only see it by
  reading the exception chain and recognizing the `fsspec.parquet` /
  `open_parquet_file` frames.
- **Reading `FileNotFoundError` literally as a missing file.** The obvious
  reading — the catalog moved, a pixel was deleted, the URL is wrong — is also a
  red herring. `curl -I` on the exact failing URL returns **HTTP 200**; the file
  is there, the endpoint is slow.
- **Treating it as a bad catalog or a SkyMapper-specific issue.** It hit multiple
  HTTP-served catalogs; the common factor is the `data.lsdb.io` HTTP transport,
  not any one catalog's data.
- **Assuming the `ServerDisconnectedError` retry covered the `FileNotFoundError`
  form.** The retry fired for the disconnect attempts, but a later pixel read
  raised `FileNotFoundError`, which was not yet a transient signature, so it was
  re-raised immediately and the batch died. Waiting did not help: every batch
  reached des_y6_gold and failed there.
- **Looking for a read-level `retries` knob.** `fsspec` 2026.4.0's
  `HTTPFileSystem` exposes no `retries` kwarg, so there is no clean
  `storage_options` one-liner; resilience has to be added around the read.

## Solution
Wrap the per-catalog read (`open + crossmatch + compute`) in a bounded retry that
fires **only** on a transient network signature and re-raises everything else
immediately. Deterministic errors are not retried: bad columns and version skew
fail loud, and "Catalogs do not overlap" is handled as a normal no-overlap
outcome (`is_no_overlap` in `matching/failover.py`), not as a failure.

Match the transient by **class name**, walking `__cause__`/`__context__`, so both
the raw `aiohttp` error and its fsspec-wrapped `TypeError` are caught without
importing aiohttp (`matching/catalog.py`). The snippet shows the original
shape (scimma/crossmatch-service#77); the code has since been refactored into
`_transient_read_signature` (returns the matched signature or `None`) behind the
public `is_transient_read_error`, and the signature list has grown —
`FileNotFoundError` was added for the slow-endpoint form
(scimma/crossmatch-service#79), and later `ClientResponseError`, `TimeoutError`
and `ClientConnectorError`. See `_TRANSIENT_READ_SIGNATURES` for the current list.

```python
_TRANSIENT_READ_SIGNATURES = (
    'ServerDisconnectedError', 'ServerTimeoutError', 'ClientConnectionError',
    'ClientOSError', 'ClientPayloadError', 'ConnectionResetError',
)

def _is_transient_read_error(exc):
    cur = exc
    seen = set()
    while cur is not None and id(cur) not in seen:
        seen.add(id(cur))
        if any(s in f'{type(cur).__name__}: {cur}' for s in _TRANSIENT_READ_SIGNATURES):
            return True
        cur = cur.__cause__ or cur.__context__
    return False
```

Attempts and backoff are env-configurable (`CROSSMATCH_READ_RETRIES` default 3,
`CROSSMATCH_READ_RETRY_BACKOFF_SECONDS`, default 1.0 s, linear: `backoff * attempt`).
Set retries to 1 to disable.

Since catalog URL failover (v0.21.0), the retry runs per catalog copy:
`read_with_failover` (`matching/failover.py`) calls the retrying read on the
current copy, and when its retries run out on a transient error it tries the next
copy in the catalog's `hats_urls`. The catalog is skipped for the batch
(`CatalogUrlsUnavailable` -> `CATALOG_SKIPPED`, published payload marked
`partial`) only when no copy serves the read, and the batch reverts only when
every catalog failed.

## Why This Works
The read is failing for a transient transport reason (a dropped/stale HTTP
keep-alive, or a slow response), not a data or logic error — proven for the
`FileNotFoundError` form by the HTTP 200 — so re-running the read on a fresh
connection almost always succeeds. Retrying only the affected catalog avoids
re-running the whole multi-catalog batch and its DB work. Matching on the
class-name string is what makes the retry robust to fsspec re-wrapping the
aiohttp error as a `TypeError` whose type is useless but whose message still
contains `ServerDisconnectedError`.

Treating `FileNotFoundError` as transient is safe for config mistakes:
requested-column and catalog-schema errors are validated up front in
`_get_catalog` (via `columns="all"` introspection) and raise `ValueError`. The
cost is that a genuinely missing file is indistinguishable from a flaky one: it
does **not** fail the batch loud. After retries run out on every copy, the
catalog is skipped for that batch (`partial` payload), and a copy that keeps
failing becomes long-failed after `CROSSMATCH_CATALOG_LONG_FAILED_SECONDS`.
Persistent `CATALOG_SKIPPED` for one catalog is therefore the signal to check
the URL by hand.

That holds only when the retry actually re-reads. When the read runs through a
distributed Dask client (as in every Celery worker), the client keeps the futures of
a failed compute, and a retry rebuilds the same task keys, so before
`_release_erred_futures` the scheduler handed every retry the stored error without
re-reading. See [A failed catalog read wedges a batch](dask-erred-futures-replay-failed-catalog-read.md).

## Prevention
- Regression coverage: `crossmatch/tests/test_catalog_read_retry.py` — transient
  detection through the wrapping `TypeError` and the cause chain,
  `test_filenotfound_from_flaky_endpoint_is_transient`,
  `test_retries_filenotfound_then_succeeds`, retry-then-succeed,
  exhaust-then-raise, and deterministic errors (`ValueError`, "Catalogs do not
  overlap") not retried. Failover behavior is in
  `crossmatch/tests/test_catalog_failover.py`.
- When a remote store surfaces a "missing" error, confirm the object actually
  exists (a direct GET) before treating it as a hard/deterministic failure;
  object stores and HTTP caches routinely mislabel transient read failures as
  404 / not-found.
- Treat every reused remote connection as droppable and add bounded retry/recycle
  at the boundary — see
  [Broker consumers wedge on "the connection is closed"](../runtime-errors/consumer-loop-stale-db-connection.md)
  (Django DB connection recycling) for the same theme.
- This only mitigates `data.lsdb.io` flakiness; sustained slowness or errors are
  an upstream host problem to raise with the LSDB data service, not an app bug.

## Related Issues
- Landed in scimma/crossmatch-service#77 (retry, `TypeError` form) and
  scimma/crossmatch-service#79 (`FileNotFoundError` form). #79 surfaced while
  recovering a crossmatch stall whose other cause was the 72h stuck-batch
  threshold (`Alert.queued_at` fix, scimma/crossmatch-service#78).
- Fail-loud crossmatch design that this retry sits in front of: `tasks/crossmatch.py`.
- [Celery soft time limit silently swallowed by the transient-read exception classifier](soft-time-limit-swallowed-by-exception-classifier.md)
  — the `__cause__`/`__context__` class-name walk introduced here (and every
  signature added to it) has a sharp edge: a Celery `SoftTimeLimitExceeded` that
  fires mid-read chains the in-flight transient via `__context__`, so the walk
  matches its signature and treats the soft limit as retryable. A type-guard
  re-raising `SoftTimeLimitExceeded` ahead of the classifier keeps control-flow
  exceptions out of the transient path.
